package com.cretas.aims.controller;

import com.cretas.aims.annotation.RequirePermission;
import com.cretas.aims.entity.learning.LearnedExpression;
import com.cretas.aims.entity.learning.LearnedExpression.SourceType;
import com.cretas.aims.repository.learning.LearnedExpressionRepository;
import com.cretas.aims.service.ActiveLearningService;
import com.cretas.aims.service.IntentEmbeddingCacheService;
import com.cretas.aims.service.consent.LearningContentRules;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.Query;
import org.springframework.http.ResponseEntity;
import org.springframework.test.util.ReflectionTestUtils;

import java.lang.reflect.Method;
import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.Optional;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

/**
 * B364 contract test: tenant-scoped admin REST endpoints for unverified learned expressions
 * and active expression recall verification guard (no Flyway schema change).
 */
class B364LearnedExpressionAdminContractTest {

    private LearnedExpressionRepository repository;
    private IntentEmbeddingCacheService cacheService;
    private ActiveLearningController controller;

    @BeforeEach
    void setUp() {
        repository = mock(LearnedExpressionRepository.class);
        cacheService = mock(IntentEmbeddingCacheService.class);
        controller = new ActiveLearningController(mock(ActiveLearningService.class));
        ReflectionTestUtils.setField(controller, "learnedExpressionRepository", repository);
        ReflectionTestUtils.setField(controller, "intentEmbeddingCacheService", cacheService);
    }

    @Test
    void adminEndpointsRequireSystemReadWritePermission() throws Exception {
        Method listMethod = ActiveLearningController.class.getMethod(
                "listUnverifiedExpressions", String.class, boolean.class, int.class);
        Method deactivateMethod = ActiveLearningController.class.getMethod(
                "deactivateExpression", String.class, String.class);

        RequirePermission listPerm = listMethod.getAnnotation(RequirePermission.class);
        RequirePermission deactivatePerm = deactivateMethod.getAnnotation(RequirePermission.class);

        assertThat(listPerm).isNotNull();
        assertThat(listPerm.value()).containsExactly("system:read_write");
        assertThat(deactivatePerm).isNotNull();
        assertThat(deactivatePerm.value()).containsExactly("system:read_write");
    }

    @Test
    void globalOrBlankFactoryIdIsRejectedForBothAdminEndpoints() {
        for (String badFactory : new String[]{null, "", "   ", "*"}) {
            ResponseEntity<Map<String, Object>> listRes =
                    controller.listUnverifiedExpressions(badFactory, false, 20);
            assertThat(listRes.getStatusCode().value()).isEqualTo(400);

            ResponseEntity<Map<String, Object>> deactivateRes =
                    controller.deactivateExpression(badFactory, "expr-1");
            assertThat(deactivateRes.getStatusCode().value()).isEqualTo(400);
        }
        verify(repository, never()).findUnverifiedByFactory(any(), eq(false), any());
        verify(repository, never()).deactivateForFactory(any(), any(), any());
    }

    @Test
    @SuppressWarnings("unchecked")
    void listUnverifiedIsStrictlyTenantScopedAndOmitsEmbeddingBlob() {
        LearnedExpression ownUnverifiedFalse = expr("e-1", "F006", SourceType.LLM_FALLBACK, false, true);
        LearnedExpression ownUnverifiedNull = expr("e-2", "F006", SourceType.USER_FEEDBACK, null, true);
        ownUnverifiedFalse.setEmbeddingVector(new byte[]{1, 2, 3, 4});
        LearnedExpression ownVerified = expr("e-3", "F006", SourceType.SEMANTIC_HIGH, true, true);
        LearnedExpression otherTenant = expr("e-4", "F999", SourceType.LLM_FALLBACK, false, true);
        LearnedExpression globalRow = expr("e-5", null, SourceType.LLM_FALLBACK, false, true);

        when(repository.findUnverifiedByFactory(eq("F006"), eq(false), any(Pageable.class)))
                .thenReturn(List.of(ownUnverifiedFalse, ownUnverifiedNull, ownVerified, otherTenant, globalRow));

        ResponseEntity<Map<String, Object>> response =
                controller.listUnverifiedExpressions("F006", false, 500);

        assertThat(response.getStatusCode().value()).isEqualTo(200);
        Map<String, Object> body = response.getBody();
        assertThat(body).isNotNull();
        assertThat(body.get("success")).isEqualTo(true);
        assertThat(body.get("total")).isEqualTo(2);

        List<Map<String, Object>> data = (List<Map<String, Object>>) body.get("data");
        assertThat(data).extracting(m -> m.get("id")).containsExactly("e-1", "e-2");
        assertThat(data).allSatisfy(m -> {
            assertThat(m.get("factoryId")).isEqualTo("F006");
            assertThat(m).doesNotContainKey("embeddingVector");
        });
    }

    @Test
    void deactivateRejectsCrossTenantOrGlobalRowsWithoutMutating() {
        when(repository.findByIdAndFactoryId("expr-other", "F006")).thenReturn(Optional.empty());
        when(repository.findByIdAndFactoryId("expr-global", "F006"))
                .thenReturn(Optional.of(expr("expr-global", null, SourceType.LLM_FALLBACK, false, true)));

        ResponseEntity<Map<String, Object>> crossTenant =
                controller.deactivateExpression("F006", "expr-other");
        assertThat(crossTenant.getStatusCode().value()).isEqualTo(404);

        ResponseEntity<Map<String, Object>> globalAttempt =
                controller.deactivateExpression("F006", "expr-global");
        assertThat(globalAttempt.getStatusCode().value()).isEqualTo(404);

        verify(repository, never()).deactivateForFactory(any(), any(), any());
        verify(cacheService, never()).removeExpressionCache(any());
    }

    @Test
    void deactivateSameTenantUpdatesScopedRowAndEvictsCache() {
        LearnedExpression own = expr("expr-own", "F006", SourceType.LLM_FALLBACK, false, true);
        when(repository.findByIdAndFactoryId("expr-own", "F006")).thenReturn(Optional.of(own));
        when(repository.deactivateForFactory(eq("expr-own"), eq("F006"), any(LocalDateTime.class)))
                .thenReturn(1);

        ResponseEntity<Map<String, Object>> response =
                controller.deactivateExpression("F006", "expr-own");

        assertThat(response.getStatusCode().value()).isEqualTo(200);
        assertThat(response.getBody()).containsEntry("success", true).containsEntry("deactivated", true);
        verify(repository).deactivateForFactory(eq("expr-own"), eq("F006"), any(LocalDateTime.class));
        verify(cacheService).removeExpressionCache("expr-own");
    }

    @Test
    void allActiveRecallRepositoryQueriesFilterOutUnverifiedRows() throws Exception {
        for (Method method : List.of(
                LearnedExpressionRepository.class.getMethod("findByExpressionHash", String.class, String.class),
                LearnedExpressionRepository.class.getMethod("findByIntentCode", String.class, String.class),
                LearnedExpressionRepository.class.getMethod("findCandidatesForSimilarMatch", String.class, int.class),
                LearnedExpressionRepository.class.getMethod("findAllWithEmbedding"),
                LearnedExpressionRepository.class.getMethod("findByFactoryIdWithEmbedding", String.class))) {
            Query query = method.getAnnotation(Query.class);
            assertThat(query).as(method.getName()).isNotNull();
            assertThat(query.value()).as(method.getName())
                    .contains("e.isVerified = true OR e.sourceType = MANUAL");
        }

        Method unverified = LearnedExpressionRepository.class.getMethod(
                "findUnverifiedByFactory", String.class, boolean.class, Pageable.class);
        assertThat(unverified.getAnnotation(Query.class).value())
                .contains("e.factoryId = :factoryId")
                .contains("e.isVerified IS NULL OR e.isVerified = false")
                .doesNotContain("e.factoryId IS NULL");

        Method deactivate = LearnedExpressionRepository.class.getMethod(
                "deactivateForFactory", String.class, String.class, LocalDateTime.class);
        assertThat(deactivate.getAnnotation(Query.class).value())
                .contains("e.id = :id AND e.factoryId = :factoryId");
    }

    @Test
    void learningContentRulesRejectsUnverifiedAutomaticRows() {
        assertThat(LearningContentRules.servable(expr("a", "F006", SourceType.LLM_FALLBACK, null, true))).isFalse();
        assertThat(LearningContentRules.servable(expr("b", "F006", SourceType.LLM_FALLBACK, false, true))).isFalse();
        assertThat(LearningContentRules.servable(expr("c", "F006", SourceType.LLM_FALLBACK, true, true))).isTrue();
        assertThat(LearningContentRules.servable(expr("d", "F006", SourceType.MANUAL, false, true))).isTrue();
        assertThat(LearningContentRules.servable(expr("e", null, SourceType.LLM_FALLBACK, true, true))).isFalse();
    }

    private static LearnedExpression expr(String id, String factoryId, SourceType source,
                                          Boolean verified, boolean active) {
        return LearnedExpression.builder()
                .id(id)
                .factoryId(factoryId)
                .intentCode("SHIPMENT_QUERY")
                .expression("查询今天的出货单")
                .expressionHash(LearnedExpression.computeHash("查询今天的出货单"))
                .sourceType(source)
                .confidence(new BigDecimal("0.8500"))
                .hitCount(1)
                .isVerified(verified)
                .isActive(active)
                .proposalCount(1)
                .build();
    }
}
