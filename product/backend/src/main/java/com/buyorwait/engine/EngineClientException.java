package com.buyorwait.engine;

/** Fixed diagnostic categories only: no remote bodies, credentials, or raw transport causes. */
public final class EngineClientException extends RuntimeException {
    public enum Kind {
        DISABLED, INVALID_REQUEST, UNAVAILABLE, AUTHENTICATION, SERVICE_UNCONFIGURED,
        CAPACITY_EXHAUSTED, CONNECTION_TIMEOUT, RESPONSE_TIMEOUT, REMOTE_TIMEOUT,
        ENGINE_FAILURE, INVALID_RESPONSE, INTERRUPTED
    }
    private final Kind kind;
    public EngineClientException(Kind kind) {
        super("Engine client failure: " + kind.name());
        this.kind = kind;
    }
    public Kind kind() { return kind; }
}
