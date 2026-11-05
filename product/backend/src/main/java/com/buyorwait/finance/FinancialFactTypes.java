package com.buyorwait.finance;

import com.fasterxml.jackson.annotation.JsonProperty;

public final class FinancialFactTypes {
    private FinancialFactTypes() {}
    public enum CashState {
        @JsonProperty("settled") SETTLED, @JsonProperty("pending") PENDING,
        @JsonProperty("scheduled") SCHEDULED, @JsonProperty("cancelled") CANCELLED,
        @JsonProperty("failed") FAILED, @JsonProperty("unrealized") UNREALIZED
    }
    public enum Confirmation {
        @JsonProperty("confirmed") CONFIRMED, @JsonProperty("unconfirmed") UNCONFIRMED,
        @JsonProperty("unknown") UNKNOWN
    }
    public enum IncomeKind {
        @JsonProperty("salary") SALARY, @JsonProperty("bonus") BONUS,
        @JsonProperty("commission") COMMISSION, @JsonProperty("refund") REFUND,
        @JsonProperty("investment_gain") INVESTMENT_GAIN, @JsonProperty("other") OTHER
    }
    public enum SameDayOrdering {
        @JsonProperty("intraday_order_required") INTRADAY_ORDER_REQUIRED,
        @JsonProperty("daily_netting_confirmed") DAILY_NETTING_CONFIRMED
    }
    public static final String BALANCE_BASIS = "settled_cash_excluding_unsettled_debits";
    public static String wire(Enum<?> value) { return value == null ? null : value.name().toLowerCase(java.util.Locale.ROOT); }
}
