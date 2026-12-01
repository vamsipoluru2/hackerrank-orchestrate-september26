package com.buyorwait.engine;

import com.buyorwait.finance.FinancialFactsRequests.SnapshotInput;
import com.buyorwait.finance.PageView;
import org.springframework.data.domain.Pageable;
import com.buyorwait.user.UserRepository;
import com.fasterxml.jackson.databind.JsonNode;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.*;
import org.springframework.web.server.ResponseStatusException;

@Service
public class EngineDecisionService {
    public record Summary(UUID id, Instant evaluatedAt, String contractVersion, String engineVersion,
            String capability, String inputFingerprint, JsonNode purchase, JsonNode result) {}
    public record Detail(Summary summary, JsonNode snapshot) {}
    public record Evaluation(String outcome, List<EngineContracts.FieldIssue> fields, Detail decision) {}
    private final FinancialSnapshotAssembler assembler;
    private final ObjectProvider<EngineClient> client;
    private final EngineDecisionStorage storage;
    private final StoredEngineDecisionRepository decisions;
    private final UserRepository users;
    public EngineDecisionService(FinancialSnapshotAssembler assembler, ObjectProvider<EngineClient> client,
            EngineDecisionStorage storage, StoredEngineDecisionRepository decisions, UserRepository users) {
        this.assembler = assembler; this.client = client; this.storage = storage;
        this.decisions = decisions; this.users = users;
    }
    // Suspend any caller transaction. Each collaborator owns its own bounded transaction.
    @Transactional(propagation = Propagation.NOT_SUPPORTED)
    public Evaluation evaluate(Authentication auth, SnapshotInput input) {
        var prepared = assembler.assemble(auth, input);
        if (!prepared.ready()) return new Evaluation(prepared.outcome(), prepared.missingInputs(), null);
        EngineClient engine = client.getIfAvailable();
        if (engine == null) throw new EngineClientException(EngineClientException.Kind.DISABLED);
        var response = engine.evaluate(prepared.snapshot());
        if (response.outcome() != EngineContracts.Outcome.COMPLETED)
            return new Evaluation(response.outcome().name().toLowerCase(java.util.Locale.ROOT), response.error().fields(), null);
        // saveValidated revalidates correlation/invariants and stores the exact prepared snapshot.
        return new Evaluation("completed", List.of(), detail(storage.saveValidated(prepared, response)));
    }
    @Transactional(readOnly = true, timeout = 5)
    public List<Summary> history(Authentication auth) {
        return decisions.findTop20ByOwnerIdOrderByCreatedAtDescIdDesc(owner(auth)).stream().map(EngineDecisionService::summary).toList();
    }
    @Transactional(readOnly = true, timeout = 5)
    public PageView<Summary> historyPage(Authentication auth, String query, String status, Pageable page) {
        return PageView.of(decisions.search(owner(auth), query, status, page).map(EngineDecisionService::summary));
    }

    @Transactional(readOnly = true, timeout = 5)
    public Detail find(Authentication auth, UUID id) {
        return detail(decisions.findByIdAndOwnerId(id, owner(auth)).orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND)));
    }
    private Long owner(Authentication auth) {
        return users.findByEmailIgnoreCase(auth.getName()).orElseThrow(() -> new ResponseStatusException(HttpStatus.UNAUTHORIZED)).getId();
    }
    private static Summary summary(StoredEngineDecision row) {
        return new Summary(row.getId(), row.getCreatedAt(), row.getContractVersion(), row.getEngineVersion(),
                row.getCapability(), row.getInputFingerprint(), row.getRequestSnapshot().get("purchase"), row.getValidatedResult());
    }
    private static Detail detail(StoredEngineDecision row) { return new Detail(summary(row), row.getRequestSnapshot()); }
}
