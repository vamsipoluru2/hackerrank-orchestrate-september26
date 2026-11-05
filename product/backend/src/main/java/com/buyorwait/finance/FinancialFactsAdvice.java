package com.buyorwait.finance;

import com.buyorwait.engine.EngineContracts.FieldIssue;
import java.util.List;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.server.ResponseStatusException;

/** Local to the V1 facts API; does not change authentication or legacy error behavior. */
@RestControllerAdvice(assignableTypes = {FinancialFactsController.class, com.buyorwait.engine.EngineDecisionController.class})
@org.springframework.core.annotation.Order(0)
public class FinancialFactsAdvice {
    public record Error(String code, List<FieldIssue> fields) {}
    @ExceptionHandler(org.springframework.web.method.annotation.MethodArgumentTypeMismatchException.class)
    ResponseEntity<Error> type(org.springframework.web.method.annotation.MethodArgumentTypeMismatchException ignored) {
        return ResponseEntity.badRequest().header("Cache-Control", "no-store").body(new Error("invalid_input", List.of(new FieldIssue("id", "invalid_value"))));
    }
    @ExceptionHandler(FinancialFactsException.class)
    ResponseEntity<Error> domain(FinancialFactsException exception) {
        return ResponseEntity.badRequest().body(new Error("invalid_input", exception.fields()));
    }
    @ExceptionHandler(MethodArgumentNotValidException.class)
    ResponseEntity<Error> validation(MethodArgumentNotValidException exception) {
        List<FieldIssue> fields = exception.getBindingResult().getFieldErrors().stream()
                .map(field -> new FieldIssue(field.getField(), "NotNull".equals(field.getCode()) ||
                        "NotBlank".equals(field.getCode()) ? "required" : "invalid_value")).toList();
        return ResponseEntity.badRequest().body(new Error("invalid_input", fields));
    }
    @ExceptionHandler(HttpMessageNotReadableException.class)
    ResponseEntity<Error> json(HttpMessageNotReadableException ignored) {
        return ResponseEntity.badRequest().body(new Error("invalid_input", List.of(new FieldIssue("$", "invalid_json_or_field_type"))));
    }
    @ExceptionHandler(ResponseStatusException.class)
    ResponseEntity<Error> status(ResponseStatusException exception) {
        return ResponseEntity.status(exception.getStatusCode()).body(new Error(
                exception.getStatusCode().value() == 404 ? "not_found" : "request_rejected", List.of()));
    }
}
