import java.math.BigDecimal;

public class PurchaseChecker {

    public static void main(String[] args) {
        BigDecimal balance = new BigDecimal("50000");
        BigDecimal essentialExpenses = new BigDecimal("20000");
        BigDecimal minimumReserve = new BigDecimal("10000");
        BigDecimal purchasePrice = new BigDecimal("15000");

        BigDecimal available = calculateAvailableAmount(
                balance, essentialExpenses, minimumReserve
        );

        System.out.println("Available for purchase: INR " + available);

        if (canAfford(available, purchasePrice)) {
            System.out.println("Purchase fits the budget.");
        } else {
            System.out.println("Purchase exceeds the budget.");
        }
    }

    static BigDecimal calculateAvailableAmount(
            BigDecimal balance,
            BigDecimal essentialExpenses,
            BigDecimal minimumReserve) {

        return balance
                .subtract(essentialExpenses)
                .subtract(minimumReserve);
    }

    static boolean canAfford(
            BigDecimal available,
            BigDecimal purchasePrice) {

        if (purchasePrice.compareTo(BigDecimal.ZERO) <= 0) {
            throw new IllegalArgumentException(
                    "Purchase price must be greater than zero."
            );
        }

        return available.compareTo(purchasePrice) >= 0;
    }
}