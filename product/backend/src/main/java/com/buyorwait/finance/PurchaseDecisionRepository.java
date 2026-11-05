package com.buyorwait.finance;

import java.util.List;
import org.springframework.data.jpa.repository.JpaRepository;

public interface PurchaseDecisionRepository extends JpaRepository<PurchaseDecision, Long> {
    List<PurchaseDecision> findTop30ByOwnerIdOrderByCreatedAtDesc(Long ownerId);
}