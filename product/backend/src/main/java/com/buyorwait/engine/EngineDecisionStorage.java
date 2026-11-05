package com.buyorwait.engine;

import com.buyorwait.user.UserRepository;
import java.util.Objects;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

/** Internal historical storage only. No API accepts browser-supplied snapshots/results. */
@Service
public class EngineDecisionStorage {
    private final UserRepository users;
    private final StoredEngineDecisionRepository decisions;
    public EngineDecisionStorage(UserRepository users, StoredEngineDecisionRepository decisions) {
        this.users = users; this.decisions = decisions;
    }
    @Transactional(propagation = Propagation.REQUIRES_NEW, timeout = 5)
    public StoredEngineDecision saveValidated(FinancialSnapshotAssembler.Prepared prepared, EngineContracts.Response result) {
        if (prepared == null || !prepared.ready() || result == null || result.outcome() != EngineContracts.Outcome.COMPLETED ||
                !Objects.equals(prepared.inputFingerprint(), SnapshotFingerprint.compute(prepared.snapshot(), prepared.balanceObservationId())))
            throw new IllegalArgumentException("Only a complete, validated historical snapshot can be stored.");
        var owner = users.findById(prepared.ownerId()).orElseThrow();
        if (!Objects.equals("subject-" + owner.getEngineSubjectRef(), prepared.snapshot().subjectRef()))
            throw new IllegalArgumentException("Snapshot ownership does not match.");
        EngineResponseValidator.validate(200, result, prepared.snapshot());
        // Historical only: never claims that today's database state still matches.
        return decisions.saveAndFlush(new StoredEngineDecision(owner, prepared, result));
    }
}
