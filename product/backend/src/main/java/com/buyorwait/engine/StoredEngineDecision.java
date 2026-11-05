package com.buyorwait.engine;

import com.buyorwait.user.AppUser;
import com.fasterxml.jackson.databind.JsonNode;
import jakarta.persistence.*;
import java.time.Instant;
import java.util.UUID;
import org.hibernate.annotations.Immutable;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

@Entity
@Immutable
@Table(name = "engine_decision")
public class StoredEngineDecision {
    @Id private UUID id;
    @ManyToOne(fetch = FetchType.LAZY, optional = false)
    @JoinColumn(name = "owner_id", nullable = false) private AppUser owner;
    @Column(name = "request_ref", nullable = false, length = 128) private String requestRef;
    @Column(name = "snapshot_ref", nullable = false, length = 128) private String snapshotRef;
    @Column(name = "contract_version", nullable = false, length = 16) private String contractVersion;
    @Column(name = "engine_version", nullable = false, length = 64) private String engineVersion;
    @Column(nullable = false, length = 64) private String capability;
    @JdbcTypeCode(SqlTypes.CHAR)
    @Column(name = "input_fingerprint", nullable = false, length = 64) private String inputFingerprint;
    @JdbcTypeCode(SqlTypes.JSON) @Column(name = "request_snapshot", nullable = false, columnDefinition = "jsonb")
    private JsonNode requestSnapshot;
    @JdbcTypeCode(SqlTypes.JSON) @Column(name = "validated_result", nullable = false, columnDefinition = "jsonb")
    private JsonNode validatedResult;
    @Column(name = "created_at", nullable = false) private Instant createdAt;
    protected StoredEngineDecision() {}
    StoredEngineDecision(AppUser owner, FinancialSnapshotAssembler.Prepared prepared, EngineContracts.Response result) {
        id = UUID.randomUUID(); this.owner = owner;
        requestRef = prepared.snapshot().requestId(); snapshotRef = prepared.snapshot().snapshotId();
        contractVersion = result.schemaVersion(); engineVersion = result.engineVersion();
        capability = prepared.snapshot().capability(); inputFingerprint = prepared.inputFingerprint();
        requestSnapshot = prepared.snapshotJson(); validatedResult = EngineClient.mapper().valueToTree(result);
        createdAt = Instant.now();
    }
    public UUID getId() { return id; }
    public Instant getCreatedAt() { return createdAt; }
    public String getContractVersion() { return contractVersion; }
    public String getEngineVersion() { return engineVersion; }
    public String getCapability() { return capability; }
    public String getInputFingerprint() { return inputFingerprint; }
    public JsonNode getRequestSnapshot() { return requestSnapshot.deepCopy(); }
    public JsonNode getValidatedResult() { return validatedResult.deepCopy(); }
}
