package com.buyorwait.finance;

import static org.assertj.core.api.Assertions.*;
import java.util.UUID;
import org.flywaydb.core.Flyway;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;

@EnabledIfEnvironmentVariable(named = "RUN_FINANCIAL_POSTGRES_TESTS", matches = "true")
class FinancialFactsMigrationTest {
    @Test void forwardMigrationsPreserveLegacyRowsWithoutInventingFacts() throws Exception {
        String schema = "legacy_" + UUID.randomUUID().toString().replace("-", "");
        Flyway.configure().dataSource(FinancialFactsDatabase.url(), FinancialFactsDatabase.user(), FinancialFactsDatabase.password())
                .schemas(schema).defaultSchema(schema).cleanDisabled(true).target("4").load().migrate();
        try (var connection = FinancialFactsDatabase.connect()) {
            connection.setSchema(schema);
            try (var statement = connection.createStatement()) {
                statement.executeUpdate("insert into app_user(id,email,password_hash,display_name,current_balance,minimum_reserve) " +
                        "values(17,'migration@example.invalid','synthetic-unused-hash','Synthetic migration',12345.67,1000.01)");
                statement.executeUpdate("insert into financial_record(id,owner_id,kind,label,amount,due_date,record_status) " +
                        "values(31,17,'INCOME','Historical legacy label',4321.09,'2026-10-01','SETTLED')");
                statement.executeUpdate("insert into purchase_decision(id,owner_id,item_name,requested_amount,safe_to_pay_now,status,recommendation,explanation) " +
                        "values(41,17,'Legacy purchase',100.01,200.02,'AFFORDABLE_NOW','PAY_NOW','Legacy explanation')");
            }
        }
        var flyway = Flyway.configure().dataSource(FinancialFactsDatabase.url(), FinancialFactsDatabase.user(), FinancialFactsDatabase.password())
                .schemas(schema).defaultSchema(schema).cleanDisabled(true).load();
        var upgraded = flyway.migrate();
        assertThat(upgraded.migrationsExecuted).isEqualTo(5);
        assertThat(upgraded.migrations).extracting(migration -> migration.version)
                .containsExactly("5", "6", "7", "8", "9");
        flyway.validate();
        assertThat(flyway.migrate().migrationsExecuted).isZero();
        try (var connection = FinancialFactsDatabase.connect()) {
            connection.setSchema(schema);
            try (var statement = connection.createStatement(); var rows = statement.executeQuery("select * from app_user where id=17")) {
                assertThat(rows.next()).isTrue();
                assertThat(rows.getBigDecimal("current_balance").toPlainString()).isEqualTo("12345.67");
                assertThat(rows.getBigDecimal("minimum_reserve").toPlainString()).isEqualTo("1000.01");
                for (String field : java.util.List.of("balance_as_of_date", "balance_basis", "financial_profile_confirmed",
                        "balance_observation_id", "engine_subject_ref", "expense_coverage_confirmed", "expected_debits_complete_through")) {
                    assertThat(rows.getObject(field)).isNull();
                }
            }
            try (var statement = connection.createStatement(); var rows = statement.executeQuery("select * from financial_record where id=31")) {
                assertThat(rows.next()).isTrue();
                assertThat(rows.getString("record_status")).isEqualTo("SETTLED");
                assertThat(rows.getDate("due_date").toString()).isEqualTo("2026-10-01");
                for (String field : java.util.List.of("settlement_date", "event_currency", "cash_state", "confirmation",
                        "income_kind", "included_in_opening_balance", "inclusion_observation_id")) assertThat(rows.getObject(field)).isNull();
            }
            try (var statement = connection.createStatement(); var rows = statement.executeQuery("select * from purchase_decision where id=41")) {
                assertThat(rows.next()).isTrue();
                assertThat(rows.getString("explanation")).isEqualTo("Legacy explanation");
                assertThat(rows.getString("status")).isEqualTo("AFFORDABLE_NOW");
                assertThat(rows.getBigDecimal("requested_amount").toPlainString()).isEqualTo("100.01");
            }
            try (var statement = connection.createStatement()) {
                assertThatThrownBy(() -> statement.executeUpdate("update financial_record set cash_state='INVENTED' where id=31"))
                        .isInstanceOf(java.sql.SQLException.class);
            }
        }
        // Schema is in the disposable test database; no clean/reset/drop against development.
    }
}
