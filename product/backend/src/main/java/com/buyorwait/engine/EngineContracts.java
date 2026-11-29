package com.buyorwait.engine;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.core.JsonGenerator;
import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.core.JsonToken;
import com.fasterxml.jackson.databind.DeserializationContext;
import com.fasterxml.jackson.databind.JsonDeserializer;
import com.fasterxml.jackson.databind.JsonSerializer;
import com.fasterxml.jackson.databind.SerializerProvider;
import com.fasterxml.jackson.databind.annotation.JsonDeserialize;
import com.fasterxml.jackson.databind.annotation.JsonSerialize;
import java.io.IOException;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.LocalDate;
import java.util.List;

/** Private wire DTOs, independent of database entities and browser/session contracts. */
public final class EngineContracts {
    private EngineContracts() {}

    // Allows signed aggregate normalization balances. Individual inputs remain
    // subject to Python's NUMERIC(19,2) contract; no rounding is performed here.
    @JsonSerialize(using = MoneySerializer.class)
    @JsonDeserialize(using = MoneyDeserializer.class)
    public record Money(BigDecimal value) {
        public Money {
            if (value == null || !value.toPlainString().matches("-?(?:0|[1-9][0-9]{0,23})(?:\\.[0-9]{1,2})?")) {
                throw new IllegalArgumentException("Money must be an exact decimal with at most two fractional digits.");
            }
            value = value.setScale(2);
        }
        public static Money of(String value) { return new Money(new BigDecimal(value)); }
    }

    public static final class MoneySerializer extends JsonSerializer<Money> {
        @Override public void serialize(Money money, JsonGenerator output, SerializerProvider provider) throws IOException {
            output.writeString(money.value().toPlainString());
        }
    }
    public static final class MoneyDeserializer extends JsonDeserializer<Money> {
        @Override public Money deserialize(JsonParser input, DeserializationContext context) throws IOException {
            if (input.currentToken() != JsonToken.VALUE_STRING ||
                    !input.getText().matches("-?(?:0|[1-9][0-9]{0,23})(?:\\.[0-9]{1,2})?")) {
                return (Money) context.handleUnexpectedToken(Money.class, input);
            }
            return Money.of(input.getText());
        }
    }

    public record Snapshot(String schemaVersion, String capability, String requestId, String snapshotId,
                           String subjectRef, Instant assembledAt, Profile profile, Coverage coverage,
                           List<Event> events, Purchase purchase) {
        public Snapshot { events = events == null ? null : List.copyOf(events); }
    }
    public record Profile(String homeCurrency, Money currentAvailableBalance, Money minimumBalanceToKeep,
                          LocalDate balanceAsOfDate, String balanceBasis) {}
    public record Coverage(LocalDate expectedDebitsCompleteThrough, Boolean confirmedByUser,
                           Boolean recurrenceInference, String sameDayCashFlowOrdering) {}
    public record Event(String eventId, String description, String direction, Money amount, String currency,
                        LocalDate settlementDate, String cashState, String confirmation,
                        Boolean includedInOpeningBalance, String incomeKind) {}
    public record Purchase(String itemName, LocalDate requestDate, Money requestedAmount,
                           LocalDate desiredCompletionDate, String planningGoal) {
        public Purchase(String itemName, LocalDate requestDate, Money requestedAmount, LocalDate desiredCompletionDate) {
            this(itemName, requestDate, requestedAmount, desiredCompletionDate, null);
        }
    }

    public enum Outcome {
        @JsonProperty("completed") COMPLETED,
        @JsonProperty("inputs_incomplete") INPUTS_INCOMPLETE,
        @JsonProperty("invalid_input") INVALID_INPUT,
        @JsonProperty("unsupported_capability") UNSUPPORTED_CAPABILITY,
        @JsonProperty("service_error") SERVICE_ERROR
    }
    public enum Affordability {
        @JsonProperty("affordable_now") AFFORDABLE_NOW,
        @JsonProperty("affordable_later") AFFORDABLE_LATER,
        @JsonProperty("not_affordable") NOT_AFFORDABLE
    }
    public enum Method {
        @JsonProperty("full_payment") FULL_PAYMENT,
        @JsonProperty("wait") WAIT,
        @JsonProperty("not_recommended") NOT_RECOMMENDED
    }
    public record Payment(LocalDate date, Money amount) {}
    public record Decision(String currency, Money amountSafeToPay, Affordability affordabilityStatus,
                           Method recommendedPaymentMethod, List<Payment> paymentPlan,
                           LocalDate earliestDateForFullPayment, List<String> spendingChangesNeeded,
                           Boolean completesByDeadline, String decisionExplanation) {}
    public record Normalization(Money effectiveOpeningBalance, List<String> reservedOpeningDebitEventIds,
                                List<String> excludedEventIds) {}
    public record FieldIssue(String path, String reason) {}
    public record Problem(String code, String message, List<FieldIssue> fields) {}
    public record PlannerChoice(String choice, LocalDate paymentDate, String source) {}
    public record Response(String schemaVersion, String engineVersion, String requestId, String snapshotId,
                           Outcome outcome, LocalDate forecastEndDate,
                           @JsonInclude(JsonInclude.Include.ALWAYS) Decision decision,
                           List<String> limitations, List<String> warnings, Normalization normalization,
                           Problem error, PlannerChoice planner) {
        public Response(String schemaVersion, String engineVersion, String requestId, String snapshotId,
                        Outcome outcome, LocalDate forecastEndDate, Decision decision, List<String> limitations,
                        List<String> warnings, Normalization normalization, Problem error) {
            this(schemaVersion, engineVersion, requestId, snapshotId, outcome, forecastEndDate, decision,
                    limitations, warnings, normalization, error, null);
        }
    }
}
