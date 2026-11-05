package com.buyorwait.engine;

import java.util.Optional;
import java.util.UUID;
import java.util.List;
import org.springframework.data.jpa.repository.JpaRepository;

public interface StoredEngineDecisionRepository extends JpaRepository<StoredEngineDecision, UUID> {
    List<StoredEngineDecision> findTop20ByOwnerIdOrderByCreatedAtDescIdDesc(Long ownerId);
    Optional<StoredEngineDecision> findByIdAndOwnerId(UUID id, Long ownerId);
}
