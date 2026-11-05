package com.buyorwait.engine;

import static com.buyorwait.engine.EngineContracts.*;
import static com.buyorwait.engine.EngineFixtures.*;
import static org.assertj.core.api.Assertions.*;

import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;

/** Opt-in, no Spring application context/database/real user data/public endpoint. */
@EnabledIfEnvironmentVariable(named = "RUN_ENGINE_SMOKE", matches = "true")
class EngineRealSmokeTest {
    @Test void evaluatesSyntheticSnapshotsAgainstRealPython() {
        EngineProperties settings = properties(System.getenv("ENGINE_BASE_URL"));
        settings.setToken(System.getenv("ENGINE_SERVICE_TOKEN"));
        Snapshot original = snapshot();
        try (EngineClient client = new EngineClient(settings)) {
            Response now = client.evaluate(original);
            assertThat(now.outcome()).isEqualTo(Outcome.COMPLETED);
            assertThat(now.decision().affordabilityStatus()).isEqualTo(Affordability.AFFORDABLE_NOW);
            assertThat(now.decision().amountSafeToPay().value().toPlainString()).isEqualTo("15000.00");

            Snapshot later = new Snapshot(original.schemaVersion(), original.capability(), original.requestId(),
                    original.snapshotId(), original.subjectRef(), original.assembledAt(), profile("12000.00"),
                    original.coverage(), List.of(original.events().getFirst(), new Event("salary-1", "Confirmed synthetic salary",
                    "credit", Money.of("50000.00"), "INR", DAY.plusDays(3), "scheduled", "confirmed", false, "salary")),
                    original.purchase());
            Response future = client.evaluate(later);
            assertThat(future.decision().affordabilityStatus()).isEqualTo(Affordability.AFFORDABLE_LATER);
            assertThat(future.decision().earliestDateForFullPayment()).isEqualTo(DAY.plusDays(3));

            Response negative = client.evaluate(withProfile(original, profile("12000.00")));
            assertThat(negative.outcome()).isEqualTo(Outcome.COMPLETED);
            assertThat(negative.decision().affordabilityStatus()).isEqualTo(Affordability.NOT_AFFORDABLE);

            Response incomplete = client.evaluate(withProfile(original, profile(null)));
            assertThat(incomplete.outcome()).isEqualTo(Outcome.INPUTS_INCOMPLETE);
            assertThat(incomplete.decision()).isNull();

            Snapshot invalid = new Snapshot(original.schemaVersion(), original.capability(), original.requestId(),
                    original.snapshotId(), original.subjectRef(), original.assembledAt(), original.profile(),
                    original.coverage(), original.events(), new Purchase("Synthetic invalid deadline", DAY,
                    Money.of("15000.00"), DAY.plusDays(91)));
            Response rejected = client.evaluate(invalid);
            assertThat(rejected.outcome()).isEqualTo(Outcome.INVALID_INPUT);
            assertThat(rejected.decision()).isNull();
        }
    }
}
