package com.buyorwait.finance;

import java.sql.Connection;
import java.sql.DriverManager;

/** Fail closed: never falls back to application/development datasource settings. */
public final class FinancialFactsDatabase {
    private FinancialFactsDatabase() {}
    public static String url() {
        String url = System.getenv("FINANCIAL_TEST_DATABASE_URL");
        if (url == null || !url.matches("jdbc:postgresql://127\\.0\\.0\\.1:[0-9]{4,5}/buyorwait_snapshot_test_[a-f0-9]{12}") ||
                url.contains(":5432/")) throw new IllegalStateException("Use the isolated financial-facts test database runner.");
        return url;
    }
    public static String user() { return required("FINANCIAL_TEST_DATABASE_USER"); }
    public static String password() { return required("FINANCIAL_TEST_DATABASE_PASSWORD"); }
    private static String required(String key) {
        String value = System.getenv(key);
        if (value == null || value.isBlank()) throw new IllegalStateException("Isolated test database configuration is missing.");
        return value;
    }
    public static Connection connect() throws Exception { return DriverManager.getConnection(url(), user(), password()); }
}
