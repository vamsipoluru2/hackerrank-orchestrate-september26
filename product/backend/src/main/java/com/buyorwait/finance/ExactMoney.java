package com.buyorwait.finance;

import com.buyorwait.engine.EngineContracts.Money;
import jakarta.validation.Constraint;
import jakarta.validation.ConstraintValidator;
import jakarta.validation.ConstraintValidatorContext;
import jakarta.validation.Payload;
import java.lang.annotation.*;

@Target({ElementType.FIELD, ElementType.PARAMETER, ElementType.RECORD_COMPONENT})
@Retention(RetentionPolicy.RUNTIME)
@Constraint(validatedBy = ExactMoney.Validator.class)
public @interface ExactMoney {
    String message() default "Use an exact decimal string with at most 17 integer and two fractional digits.";
    Class<?>[] groups() default {};
    Class<? extends Payload>[] payload() default {};
    boolean positive() default false;
    class Validator implements ConstraintValidator<ExactMoney, Money> {
        private boolean positive;
        @Override public void initialize(ExactMoney annotation) { positive = annotation.positive(); }
        @Override public boolean isValid(Money money, ConstraintValidatorContext context) {
            if (money == null) return true;
            return money.value().precision() - money.value().scale() <= 17 &&
                    (positive ? money.value().signum() > 0 : money.value().signum() >= 0);
        }
    }
}
