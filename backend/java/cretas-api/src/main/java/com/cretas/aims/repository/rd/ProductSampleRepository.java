package com.cretas.aims.repository.rd;

import com.cretas.aims.entity.rd.ProductSample;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;

import java.util.Collection;
import java.util.List;
import java.util.Optional;

@Repository
public interface ProductSampleRepository extends JpaRepository<ProductSample, String> {
    Page<ProductSample> findByFactoryIdAndDeletedAtIsNull(String factoryId, Pageable pageable);
    Page<ProductSample> findByFactoryIdAndStatusAndDeletedAtIsNull(String factoryId, String status, Pageable pageable);
    List<ProductSample> findByRdRequestIdAndDeletedAtIsNull(String rdRequestId);

    /** Factory-scoped lookup — enforces tenant isolation. */
    Optional<ProductSample> findByIdAndFactoryIdAndDeletedAtIsNull(String id, String factoryId);

    /** Factory-scoped batch lookup for DTO enrichment. */
    List<ProductSample> findByFactoryIdAndIdInAndDeletedAtIsNull(String factoryId, Collection<String> ids);

    /** Factory-scoped keyword search on sample name or sampleCode (case-insensitive). */
    @Query("SELECT s FROM ProductSample s "
            + "WHERE s.factoryId = :factoryId AND s.deletedAt IS NULL "
            + "AND (:keyword = '' OR LOWER(s.name) LIKE LOWER(CONCAT('%', :keyword, '%')) "
            + "OR LOWER(s.sampleCode) LIKE LOWER(CONCAT('%', :keyword, '%'))) "
            + "ORDER BY s.updatedAt DESC, s.id DESC")
    Page<ProductSample> searchByFactoryAndKeyword(
            @Param("factoryId") String factoryId,
            @Param("keyword") String keyword,
            Pageable pageable);
}
