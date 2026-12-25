package com.cretas.aims.service.production;

import com.cretas.aims.entity.Factory;
import com.cretas.aims.entity.ProductType;
import com.cretas.aims.entity.ProductionPlan;
import com.cretas.aims.entity.User;
import com.cretas.aims.entity.enums.PlanSourceType;
import com.cretas.aims.entity.enums.ProductionPlanStatus;
import com.cretas.aims.entity.rd.ProductSample;
import com.cretas.aims.repository.FactoryRepository;
import com.cretas.aims.repository.ProductTypeRepository;
import com.cretas.aims.repository.ProductionPlanRepository;
import com.cretas.aims.repository.UserRepository;
import com.cretas.aims.repository.rd.ProductSampleRepository;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.autoconfigure.domain.EntityScan;
import org.springframework.boot.test.autoconfigure.jdbc.AutoConfigureTestDatabase;
import org.springframework.boot.test.autoconfigure.orm.jpa.DataJpaTest;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.jpa.repository.config.EnableJpaRepositories;
import org.springframework.test.context.ActiveProfiles;

import java.math.BigDecimal;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * Real JPA context verification for ProductionPlan trial fields, ProductSampleRepository
 * tenant-scoped keyword search, and Flyway migration SQL contract.
 */
@DataJpaTest(showSql = false, properties = {"spring.flyway.enabled=false"})
@ActiveProfiles("test")
@AutoConfigureTestDatabase(replace = AutoConfigureTestDatabase.Replace.NONE)
@EntityScan(basePackages = "com.cretas.aims.entity")
@EnableJpaRepositories(basePackages = "com.cretas.aims.repository")
class ProductionPlanTrialJpaContractTest {

    @Autowired
    private ProductionPlanRepository productionPlanRepository;

    @Autowired
    private ProductSampleRepository productSampleRepository;

    @Autowired
    private FactoryRepository factoryRepository;

    @Autowired
    private UserRepository userRepository;

    @Autowired
    private ProductTypeRepository productTypeRepository;

    @Test
    void migrationAddsTrialColumnsAndPartialIndexCompatibleWithPg13() throws Exception {
        Path sqlPath = Path.of("src/main/resources/db/flyway/V20261225_01__production_plan_trial_fields.sql");
        assertThat(sqlPath).exists();
        String sql = Files.readString(sqlPath);
        assertThat(sql)
                .contains("is_trial BOOLEAN NOT NULL DEFAULT FALSE")
                .contains("trial_sample_id VARCHAR(191)")
                .contains("CREATE INDEX IF NOT EXISTS idx_production_plans_factory_trial")
                .contains("WHERE is_trial = TRUE");
    }

    @Test
    void persistsTrialFieldsOnProductionPlanAndSearchesSamplesByFactoryAndKeyword() {
        String factoryA = "FT-" + UUID.randomUUID().toString().substring(0, 8);
        String factoryB = "FO-" + UUID.randomUUID().toString().substring(0, 8);

        ProductSample activeA = new ProductSample();
        activeA.setFactoryId(factoryA);
        activeA.setSampleCode("RD-ALPHA-01");
        activeA.setName("黑椒牛肉粒");
        activeA.setStatus("APPROVED");
        activeA = productSampleRepository.saveAndFlush(activeA);

        ProductSample deletedA = new ProductSample();
        deletedA.setFactoryId(factoryA);
        deletedA.setSampleCode("RD-ALPHA-02");
        deletedA.setName("黑椒已删除");
        deletedA.setStatus("DRAFT");
        deletedA.setDeletedAt(LocalDateTime.now());
        productSampleRepository.saveAndFlush(deletedA);

        ProductSample otherFactory = new ProductSample();
        otherFactory.setFactoryId(factoryB);
        otherFactory.setSampleCode("RD-ALPHA-99");
        otherFactory.setName("黑椒外厂样品");
        otherFactory.setStatus("APPROVED");
        productSampleRepository.saveAndFlush(otherFactory);

        Page<ProductSample> byName = productSampleRepository.searchByFactoryAndKeyword(
                factoryA, "黑椒", PageRequest.of(0, 20));
        assertThat(byName.getContent()).extracting(ProductSample::getId).containsExactly(activeA.getId());

        Page<ProductSample> byCode = productSampleRepository.searchByFactoryAndKeyword(
                factoryA, "alpha-01", PageRequest.of(0, 20));
        assertThat(byCode.getContent()).extracting(ProductSample::getId).containsExactly(activeA.getId());

        assertThat(productSampleRepository.findByIdAndFactoryIdAndDeletedAtIsNull(activeA.getId(), factoryB))
                .isEmpty();

        Factory factory = new Factory();
        factory.setId(factoryA);
        factory.setName("Trial Test Factory");
        factoryRepository.saveAndFlush(factory);

        User user = new User();
        user.setFactoryId(factoryA);
        user.setUsername("trial_user_" + UUID.randomUUID().toString().substring(0, 8));
        user.setPasswordHash("hashed");
        user.setFullName("Trial User");
        user.setIsActive(true);
        user = userRepository.saveAndFlush(user);

        ProductType pt = new ProductType();
        pt.setId("PT-" + UUID.randomUUID().toString().substring(0, 8));
        pt.setFactoryId(factoryA);
        pt.setName("试制产品");
        pt.setCode("CODE-" + UUID.randomUUID().toString().substring(0, 8));
        pt.setUnit("盒");
        pt.setCreatedBy(user.getId());
        pt = productTypeRepository.saveAndFlush(pt);

        ProductionPlan trialPlan = new ProductionPlan();
        trialPlan.setId("PP-" + UUID.randomUUID());
        trialPlan.setFactoryId(factoryA);
        trialPlan.setPlanNumber("PLAN-TRIAL-" + UUID.randomUUID().toString().substring(0, 8));
        trialPlan.setProductTypeId(pt.getId());
        trialPlan.setPlannedQuantity(new BigDecimal("12.00"));
        trialPlan.setPlannedUnit("盒");
        trialPlan.setPlannedDate(LocalDate.now());
        trialPlan.setStatus(ProductionPlanStatus.PENDING);
        trialPlan.setSourceType(PlanSourceType.MANUAL);
        trialPlan.setSourceOrderId(null);
        trialPlan.setIsTrial(true);
        trialPlan.setTrialSampleId(activeA.getId());
        trialPlan.setCreatedBy(user.getId());
        productionPlanRepository.saveAndFlush(trialPlan);

        ProductionPlan reloaded = productionPlanRepository.findByIdAndFactoryId(trialPlan.getId(), factoryA)
                .orElseThrow();
        assertThat(reloaded.getIsTrial()).isTrue();
        assertThat(reloaded.getTrialSampleId()).isEqualTo(activeA.getId());
        assertThat(reloaded.getSourceOrderId()).isNull();
    }
}
