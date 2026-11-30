package com.buyorwait.engine;

import static com.buyorwait.engine.EngineClientException.Kind.*;
import static com.buyorwait.engine.EngineContracts.*;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.HashSet;
import java.util.List;
import java.util.Objects;
import java.util.Set;

/** Checks wire/invariant consistency, not a second financial forecast implementation. */
final class EngineResponseValidator {
    private static final Set<String> LIMITATIONS = Set.of("supplied_data_only", "no_recurrence_inference", "full_payment_only");
    private EngineResponseValidator() {}

    static Response validate(int status, Response result, Snapshot sent) {
        require("1.0".equals(result.schemaVersion()) && result.outcome() != null);
        boolean correlated = Objects.equals(sent.requestId(), result.requestId()) &&
                             Objects.equals(sent.snapshotId(), result.snapshotId());
        if (result.outcome() == Outcome.COMPLETED) {
            require(status == 200 && correlated && "structured-v1.1.0".equals(result.engineVersion()));
            completed(result, sent);
            return result;
        }
        require(result.decision() == null && result.planner() == null && result.error() != null && result.engineVersion() == null &&
                result.forecastEndDate() == null && result.normalization() == null &&
                result.limitations() == null && result.warnings() == null);
        Problem error = result.error();
        require(text(error.code(), 80) && text(error.message(), 512));
        // Transport errors cannot safely recover request identifiers. Both may be absent;
        // if either is supplied, validate the complete pair instead of accepting a mismatch.
        require(correlated || (result.requestId() == null && result.snapshotId() == null));
        if (result.outcome() == Outcome.SERVICE_ERROR) {
            require(error.fields() == null);
            EngineClientException.Kind kind = switch (status + ":" + error.code()) {
                case "401:service_unauthorized" -> AUTHENTICATION;
                case "503:engine_unconfigured" -> SERVICE_UNCONFIGURED;
                case "503:engine_busy" -> CAPACITY_EXHAUSTED;
                case "503:engine_unavailable" -> UNAVAILABLE;
                case "504:engine_timeout" -> REMOTE_TIMEOUT;
                case "500:engine_internal_error" -> ENGINE_FAILURE;
                default -> INVALID_RESPONSE;
            };
            throw new EngineClientException(kind);
        }
        if (result.outcome() == Outcome.INPUTS_INCOMPLETE || result.outcome() == Outcome.UNSUPPORTED_CAPABILITY) {
            require(status == 422 && correlated);
            require(error.code().equals(result.outcome() == Outcome.INPUTS_INCOMPLETE ?
                    "inputs_incomplete" : "unsupported_capability"));
            fields(error.fields());
        } else {
            require(result.outcome() == Outcome.INVALID_INPUT);
            if ("invalid_input".equals(error.code())) {
                require(status == 400 && correlated);
                fields(error.fields());
            } else {
                require((status == 400 && error.code().equals("invalid_json")) ||
                        (status == 413 && Set.of("request_too_large", "event_limit_exceeded").contains(error.code())) ||
                        (status == 415 && error.code().equals("unsupported_media_type")));
                require(error.fields() == null);
            }
        }
        return result;
    }

    private static void fields(List<FieldIssue> fields) {
        require(fields != null && !fields.isEmpty() && fields.size() <= 32);
        for (FieldIssue field : fields) require(field != null && text(field.path(), 200) && text(field.reason(), 160));
    }

    private static void completed(Response result, Snapshot sent) {
        require("1.0".equals(sent.schemaVersion()) && "structured_full_payment_v1".equals(sent.capability()));
        require(result.error() == null && sent.purchase() != null && sent.profile() != null && sent.coverage() != null);
        LocalDate date = sent.purchase().requestDate();
        LocalDate deadline = sent.purchase().desiredCompletionDate();
        require(date != null && deadline != null && sent.purchase().requestedAmount() != null);
        require(date.plusDays(90).equals(result.forecastEndDate()));
        Decision decision = result.decision();
        require(decision != null && Set.of("INR", "USD", "EUR", "ZAR", "IDR").contains(decision.currency()) &&
                Objects.equals(sent.profile().homeCurrency(), decision.currency()) &&
                decision.amountSafeToPay() != null && decision.affordabilityStatus() != null &&
                decision.recommendedPaymentMethod() != null && decision.paymentPlan() != null &&
                decision.spendingChangesNeeded() != null && decision.spendingChangesNeeded().isEmpty() &&
                decision.completesByDeadline() != null && text(decision.decisionExplanation(), 8192));
        BigDecimal price = sent.purchase().requestedAmount().value();
        BigDecimal safe = decision.amountSafeToPay().value();
        require(price.signum() > 0 && safe.signum() >= 0 && safe.compareTo(price) <= 0);
        require(result.limitations() != null && result.limitations().size() == LIMITATIONS.size() &&
                new HashSet<>(result.limitations()).equals(LIMITATIONS));
        strings(result.warnings(), 32, 160);
        String orderingWarning = "daily_netting_confirmed".equals(sent.coverage().sameDayCashFlowOrdering()) ?
                "same_day_flows_netted_as_confirmed" : "same_day_debits_before_credits";
        require(result.warnings().contains(orderingWarning));
        require(!result.warnings().contains(orderingWarning.equals("same_day_debits_before_credits") ?
                "same_day_flows_netted_as_confirmed" : "same_day_debits_before_credits"));
        normalization(result.normalization(), sent);
        PlannerChoice choice = result.planner();
        if (choice != null) {
            require(Set.of("llm", "offline").contains(choice.source()) && choice.choice() != null &&
                    (!"llm".equals(choice.source()) || !result.warnings().contains("ai_plan_unavailable")));
            LocalDate earliest = decision.earliestDateForFullPayment();
            switch (choice.choice()) {
                case "defer" -> require(choice.paymentDate() == null);
                case "earliest" -> require(earliest != null && !earliest.isAfter(deadline) && earliest.equals(choice.paymentDate()));
                case "deadline" -> require(earliest != null && !earliest.isAfter(deadline) && deadline.equals(choice.paymentDate()));
                default -> throw new EngineClientException(INVALID_RESPONSE);
            }
        }

        switch (decision.affordabilityStatus()) {
            case NOT_AFFORDABLE -> require(decision.recommendedPaymentMethod() == Method.NOT_RECOMMENDED &&
                    decision.paymentPlan().isEmpty() && decision.earliestDateForFullPayment() == null &&
                    !decision.completesByDeadline() && safe.compareTo(price) < 0);
            case AFFORDABLE_NOW, AFFORDABLE_LATER -> {
                if (!decision.completesByDeadline()) {
                    LocalDate capacityDate = decision.earliestDateForFullPayment();
                    require(decision.affordabilityStatus() == Affordability.AFFORDABLE_LATER &&
                            decision.recommendedPaymentMethod() == Method.NOT_RECOMMENDED &&
                            decision.paymentPlan().isEmpty() && capacityDate != null &&
                            capacityDate.isAfter(date) && capacityDate.isAfter(deadline) &&
                            !capacityDate.isAfter(result.forecastEndDate()) && safe.compareTo(price) < 0 &&
                            result.warnings().contains("desired_completion_date_not_met"));
                    break;
                }
                require(decision.paymentPlan().size() == 1);
                Payment payment = decision.paymentPlan().getFirst();
                require(payment != null && payment.amount() != null && payment.date() != null &&
                        payment.amount().value().compareTo(price) == 0 && !payment.date().isBefore(date) &&
                        !payment.date().isAfter(result.forecastEndDate()) &&
                        payment.date().equals(decision.earliestDateForFullPayment()) &&
                        !payment.date().isAfter(deadline));
                if (decision.affordabilityStatus() == Affordability.AFFORDABLE_NOW) {
                    require(decision.recommendedPaymentMethod() == Method.FULL_PAYMENT &&
                            payment.date().equals(date) && safe.compareTo(price) == 0);
                } else {
                    require(decision.recommendedPaymentMethod() == Method.WAIT &&
                            payment.date().isAfter(date) && safe.compareTo(price) < 0);
                }
            }
        }
    }

    private static void normalization(Normalization normalization, Snapshot sent) {
        require(normalization != null && normalization.effectiveOpeningBalance() != null && sent.events() != null);
        strings(normalization.reservedOpeningDebitEventIds(), 1000, 128);
        strings(normalization.excludedEventIds(), 1000, 128);
        Set<String> known = new HashSet<>();
        for (Event event : sent.events()) {
            require(event != null && EngineClient.reference(event.eventId()) && known.add(event.eventId()));
        }
        Set<String> seen = new HashSet<>();
        for (String reference : normalization.reservedOpeningDebitEventIds()) require(known.contains(reference) && seen.add(reference));
        for (String reference : normalization.excludedEventIds()) require(known.contains(reference) && seen.add(reference));
    }

    private static void strings(List<String> values, int maximum, int width) {
        require(values != null && values.size() <= maximum);
        for (String value : values) require(text(value, width));
    }
    private static boolean text(String value, int maximum) { return value != null && !value.isBlank() && value.length() <= maximum; }
    private static void require(boolean condition) { if (!condition) throw new EngineClientException(INVALID_RESPONSE); }
}
