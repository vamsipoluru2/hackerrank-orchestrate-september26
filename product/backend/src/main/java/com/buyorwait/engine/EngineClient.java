package com.buyorwait.engine;

import static com.buyorwait.engine.EngineClientException.Kind.*;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.core.JsonParser;
import com.fasterxml.jackson.core.JsonToken;
import com.fasterxml.jackson.core.StreamReadFeature;
import com.fasterxml.jackson.databind.DeserializationContext;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonDeserializer;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.MapperFeature;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.SerializationFeature;
import com.fasterxml.jackson.databind.cfg.CoercionAction;
import com.fasterxml.jackson.databind.cfg.CoercionInputShape;
import com.fasterxml.jackson.databind.json.JsonMapper;
import com.fasterxml.jackson.databind.type.LogicalType;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.net.Proxy;
import java.net.ProxySelector;
import java.net.SocketAddress;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpConnectTimeoutException;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.net.http.HttpTimeoutException;
import java.nio.ByteBuffer;
import java.time.Duration;
import java.time.LocalDate;
import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CompletionStage;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.Flow;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import com.buyorwait.engine.EngineContracts.Response;
import com.buyorwait.engine.EngineContracts.Snapshot;

/** One request, no application retries, redirects, cookies, fallback or persistence. */
public final class EngineClient implements AutoCloseable {
    static final int MAX_RESPONSE_BYTES = 512 * 1024;
    private final HttpClient http;
    private final URI endpoint;
    private final String authorization;
    private final Duration responseTimeout;
    private final ObjectMapper json;

    public EngineClient(EngineProperties properties) {
        properties.validate();
        endpoint = properties.endpoint();
        authorization = "Bearer " + properties.getToken();
        responseTimeout = properties.getResponseTimeout();
        http = HttpClient.newBuilder().connectTimeout(properties.getConnectTimeout())
                .followRedirects(HttpClient.Redirect.NEVER).version(HttpClient.Version.HTTP_1_1)
                .proxy(new ProxySelector() {
                    @Override public List<Proxy> select(URI uri) { return List.of(Proxy.NO_PROXY); }
                    @Override public void connectFailed(URI uri, SocketAddress address, IOException failure) {}
                }).build();
        json = mapper();
    }

    static ObjectMapper mapper() {
        JavaTimeModule dates = new JavaTimeModule();
        dates.addDeserializer(LocalDate.class, new JsonDeserializer<>() {
            @Override public LocalDate deserialize(JsonParser input, DeserializationContext context) throws IOException {
                if (input.currentToken() != JsonToken.VALUE_STRING ||
                        !input.getText().matches("[0-9]{4}-[0-9]{2}-[0-9]{2}")) {
                    return (LocalDate) context.handleUnexpectedToken(LocalDate.class, input);
                }
                try { return LocalDate.parse(input.getText()); }
                catch (RuntimeException exception) { throw new IOException("Invalid engine date."); }
            }
        });
        ObjectMapper mapper = JsonMapper.builder().addModule(dates)
                .propertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE)
                .serializationInclusion(JsonInclude.Include.NON_NULL)
                .disable(SerializationFeature.WRITE_DATES_AS_TIMESTAMPS)
                .disable(MapperFeature.ALLOW_COERCION_OF_SCALARS)
                .enable(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES)
                .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS)
                .enable(StreamReadFeature.STRICT_DUPLICATE_DETECTION).build();
        for (CoercionInputShape shape : List.of(CoercionInputShape.Integer,
                CoercionInputShape.Float, CoercionInputShape.Boolean)) {
            mapper.coercionConfigFor(LogicalType.Textual).setCoercion(shape, CoercionAction.Fail);
        }
        return mapper;
    }

    public Response evaluate(Snapshot snapshot) {
        byte[] body;
        try {
            if (snapshot == null || !reference(snapshot.requestId()) || !reference(snapshot.snapshotId()) ||
                    !reference(snapshot.subjectRef())) throw new IllegalArgumentException();
            body = json.writeValueAsBytes(snapshot);
            if (body.length > 1024 * 1024 || (snapshot.events() != null && snapshot.events().size() > 1000)) {
                throw new IllegalArgumentException();
            }
        } catch (Exception exception) { throw new EngineClientException(INVALID_REQUEST); }
        HttpRequest request = HttpRequest.newBuilder(endpoint).timeout(responseTimeout)
                .header("Authorization", authorization).header("Content-Type", "application/json")
                .header("Accept", "application/json").POST(HttpRequest.BodyPublishers.ofByteArray(body)).build();
        CompletableFuture<HttpResponse<byte[]>> pending = http.sendAsync(request, ignored -> new BoundedBody());
        HttpResponse<byte[]> remote;
        try {
            // Unlike a headers-only wait, this future completes after the bounded body subscriber.
            remote = pending.get(responseTimeout.toNanos(), TimeUnit.NANOSECONDS);
        } catch (TimeoutException exception) {
            pending.cancel(true);
            throw new EngineClientException(RESPONSE_TIMEOUT);
        } catch (InterruptedException exception) {
            pending.cancel(true);
            Thread.currentThread().interrupt();
            throw new EngineClientException(INTERRUPTED);
        } catch (ExecutionException exception) {
            Throwable cause = exception.getCause();
            while (cause != null) {
                if (cause instanceof ResponseTooLarge) throw new EngineClientException(INVALID_RESPONSE);
                if (cause instanceof HttpConnectTimeoutException) throw new EngineClientException(CONNECTION_TIMEOUT);
                if (cause instanceof HttpTimeoutException) throw new EngineClientException(RESPONSE_TIMEOUT);
                cause = cause.getCause();
            }
            throw new EngineClientException(UNAVAILABLE);
        }
        try {
            String contentType = remote.headers().firstValue("Content-Type").orElse("");
            if (!contentType.split(";", 2)[0].trim().equalsIgnoreCase("application/json")) {
                throw new EngineClientException(INVALID_RESPONSE);
            }
            JsonNode tree = json.readTree(remote.body());
            if (tree == null || !tree.isObject() || !tree.has("decision")) throw new EngineClientException(INVALID_RESPONSE);
            Response result = json.treeToValue(tree, Response.class);
            return EngineResponseValidator.validate(remote.statusCode(), result, snapshot);
        } catch (EngineClientException exception) { throw exception; }
        catch (Exception exception) { throw new EngineClientException(INVALID_RESPONSE); }
    }

    static boolean reference(String value) { return value != null && value.matches("[A-Za-z0-9][A-Za-z0-9._:-]{0,127}"); }
    @Override public void close() { http.shutdownNow(); }
    @Override public String toString() { return "EngineClient[settings redacted]"; }

    private static final class ResponseTooLarge extends IOException {}
    private static final class BoundedBody implements HttpResponse.BodySubscriber<byte[]> {
        private final CompletableFuture<byte[]> result = new CompletableFuture<>();
        private final ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        private Flow.Subscription subscription;
        @Override public CompletionStage<byte[]> getBody() { return result; }
        @Override public void onSubscribe(Flow.Subscription value) { subscription = value; value.request(1); }
        @Override public void onNext(List<ByteBuffer> buffers) {
            for (ByteBuffer buffer : buffers) {
                if (buffer.remaining() > MAX_RESPONSE_BYTES - bytes.size()) {
                    subscription.cancel(); result.completeExceptionally(new ResponseTooLarge()); return;
                }
                byte[] chunk = new byte[buffer.remaining()];
                buffer.get(chunk); bytes.writeBytes(chunk);
            }
            subscription.request(1);
        }
        @Override public void onError(Throwable failure) { result.completeExceptionally(failure); }
        @Override public void onComplete() { result.complete(bytes.toByteArray()); }
    }
}
