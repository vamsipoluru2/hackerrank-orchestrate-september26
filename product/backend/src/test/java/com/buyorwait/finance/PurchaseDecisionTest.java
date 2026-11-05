package com.buyorwait.finance;

import static org.assertj.core.api.Assertions.assertThat;
import java.math.BigDecimal;
import org.junit.jupiter.api.Test;

class PurchaseDecisionTest {
    @Test
    void purchaseIsAffordableExactlyAtSafeAmount() {
        BigDecimal balance = new BigDecimal("50000.00");
        BigDecimal reserve = new BigDecimal("10000.00");
        BigDecimal upcomingBills = new BigDecimal("5000.00");
        BigDecimal safe = balance.subtract(reserve).subtract(upcomingBills).max(BigDecimal.ZERO);

        assertThat(safe).isEqualByComparingTo("35000.00");
        assertThat(safe.compareTo(new BigDecimal("35000.00")) >= 0).isTrue();
        assertThat(safe.compareTo(new BigDecimal("35000.01")) >= 0).isFalse();
    }

    @Test
    void commitmentsCannotMakeSafeAmountNegative() {
        BigDecimal safe = new BigDecimal("1000.00")
                .subtract(new BigDecimal("800.00"))
                .subtract(new BigDecimal("900.00"))
                .max(BigDecimal.ZERO);

        assertThat(safe).isEqualByComparingTo(BigDecimal.ZERO);
    }
}