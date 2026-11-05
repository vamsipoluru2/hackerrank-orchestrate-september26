package com.buyorwait.engine;

import java.util.Map;
import org.springframework.dao.DataAccessException;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestControllerAdvice(assignableTypes = EngineDecisionController.class)
@org.springframework.core.annotation.Order(1)
public class EngineDecisionAdvice {
    @ExceptionHandler(EngineClientException.class)
    ResponseEntity<?> engine(EngineClientException error) {
        int status = switch (error.kind()) {
            case CONNECTION_TIMEOUT, RESPONSE_TIMEOUT, REMOTE_TIMEOUT -> 504;
            case INVALID_RESPONSE, AUTHENTICATION, ENGINE_FAILURE, INVALID_REQUEST -> 502;
            default -> 503;
        };
        return failure(status, "engine_" + error.kind().name().toLowerCase(java.util.Locale.ROOT),
                status == 504 ? "The forecast engine timed out. No financial decision was returned." :
                "The forecast engine is unavailable or could not return a valid result. No financial decision was returned.");
    }
    @ExceptionHandler(DataAccessException.class)
    ResponseEntity<?> database(DataAccessException ignored) {
        return failure(503, "decision_storage_unavailable", "Could not confirm decision storage. Check forecast history before submitting again.");
    }
    @ExceptionHandler(Exception.class)
    ResponseEntity<?> unexpected(Exception ignored) {
        return failure(500, "decision_internal_error", "The forecast request could not be completed. Check history before submitting again.");
    }
    static ResponseEntity<?> failure(int status, String code, String message) {
        return ResponseEntity.status(status).header("Cache-Control", "no-store")
                .body(Map.of("outcome", "service_error", "code", code, "message", message));
    }
}
