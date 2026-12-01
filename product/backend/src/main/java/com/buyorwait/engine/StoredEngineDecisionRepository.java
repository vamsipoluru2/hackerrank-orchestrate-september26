package com.buyorwait.engine;

import java.util.Optional;
import java.util.UUID;
import java.util.List;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface StoredEngineDecisionRepository extends JpaRepository<StoredEngineDecision, UUID> {
    List<StoredEngineDecision> findTop20ByOwnerIdOrderByCreatedAtDescIdDesc(Long ownerId);
    String PAGE_FILTER = """
            from engine_decision where owner_id = :owner and
            (:query = '' or strpos(lower(request_snapshot #>> '{purchase,item_name}'), :query) > 0) and
            (:status = '' or validated_result #>> '{decision,affordability_status}' = :status)
            """;
    @Query(value = "select * " + PAGE_FILTER + " order by created_at desc, id desc",
            countQuery = "select count(*) " + PAGE_FILTER, nativeQuery = true)
    Page<StoredEngineDecision> search(@Param("owner") Long owner, @Param("query") String query,
                                      @Param("status") String status, Pageable page);
    Optional<StoredEngineDecision> findByIdAndOwnerId(UUID id, Long ownerId);
}
