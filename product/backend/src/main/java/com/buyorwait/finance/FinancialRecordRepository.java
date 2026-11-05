package com.buyorwait.finance;

import java.time.LocalDate;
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
    List<FinancialRecord> findByOwnerIdOrderByDueDateAsc(Long ownerId);
    List<FinancialRecord> findByOwnerIdAndStatusAndDueDateGreaterThanEqual(Long ownerId, RecordStatus status, LocalDate date);
    long deleteByIdAndOwnerId(Long id, Long ownerId);
}
