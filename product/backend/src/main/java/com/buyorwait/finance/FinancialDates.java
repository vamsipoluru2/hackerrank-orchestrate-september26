package com.buyorwait.finance;

import java.time.LocalDate;

/** Python date supports years 1..9999; Java's wider proleptic dates must not leak through. */
public final class FinancialDates {
    private FinancialDates() {}
    public static void requireSupported(LocalDate date, String field) {
        if (date == null || date.getYear() < 1 || date.getYear() > 9999)
            throw new FinancialFactsException(field, "expected_supported_iso_date");
    }
}
