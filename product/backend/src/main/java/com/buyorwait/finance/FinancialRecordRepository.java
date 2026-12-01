package com.buyorwait.finance;

import java.math.BigDecimal;
import java.time.LocalDate;
import org.springframework.data.domain.Page;
import java.util.List;
import java.util.Optional;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.data.jpa.repository.JpaRepository;

public interface FinancialRecordRepository extends JpaRepository<FinancialRecord, Long> {
    Optional<FinancialRecord> findByIdAndOwnerId(Long id, Long ownerId);
    @Query("select r from FinancialRecord r where r.owner.id = :owner and " +
            "(r.settlementDate is null or r.settlementDate <= :end) order by r.id")
    List<FinancialRecord> findSnapshotRecords(@Param("owner") Long ownerId, @Param("end") LocalDate end, Pageable limit);
    @Query("select r from FinancialRecord r where r.owner.id = :owner and " +
            "(:kind is null or r.kind = :kind) and (:status is null or r.status = :status) and " +
            "(:query = '' or locate(:query, lower(r.label)) > 0)")
    Page<FinancialRecord> search(@Param("owner") Long ownerId, @Param("query") String query,
            @Param("kind") RecordKind kind, @Param("status") RecordStatus status, Pageable page);

    @Query("select r.kind as kind, r.eventCurrency as currency, sum(r.amount) as amount, count(r) as count " +
            "from FinancialRecord r where r.owner.id = :owner and r.status = :status " +
            "group by r.kind, r.eventCurrency order by r.kind, r.eventCurrency")
    List<UpcomingGroup> groupByKindAndCurrency(@Param("owner") Long ownerId, @Param("status") RecordStatus status);

    interface UpcomingGroup {
        RecordKind getKind();
        String getCurrency();
        BigDecimal getAmount();
        long getCount();
    }

    long countByOwnerId(Long ownerId);
    List<FinancialRecord> findByOwnerIdOrderByDueDateAsc(Long ownerId);
    List<FinancialRecord> findByOwnerIdAndStatusAndDueDateGreaterThanEqual(Long ownerId, RecordStatus status, LocalDate date);
    long deleteByIdAndOwnerId(Long id, Long ownerId);
}
