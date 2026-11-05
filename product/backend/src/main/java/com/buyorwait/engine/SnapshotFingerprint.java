package com.buyorwait.engine;

import com.fasterxml.jackson.databind.node.ObjectNode;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.UUID;

final class SnapshotFingerprint {
    private SnapshotFingerprint() {}
    static String compute(EngineContracts.Snapshot snapshot, UUID observation) {
        try {
            ObjectNode node = EngineClient.mapper().valueToTree(snapshot);
            node.remove(java.util.List.of("request_id", "snapshot_id", "assembled_at"));
            node.put("balance_observation_id", observation.toString());
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                    .digest(EngineClient.mapper().writeValueAsBytes(node)));
        } catch (Exception exception) { throw new IllegalStateException("Snapshot fingerprint could not be generated."); }
    }
}
