package com.buyorwait.finance;

import com.buyorwait.engine.EngineContracts.FieldIssue;
import java.util.List;

public final class FinancialFactsException extends RuntimeException {
    private final List<FieldIssue> fields;
    public FinancialFactsException(String field, String reason) {
        super("Financial facts require correction.");
        fields = List.of(new FieldIssue(field, reason));
    }
    public List<FieldIssue> fields() { return fields; }
}
