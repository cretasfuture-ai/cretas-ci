package com.cretas.aims.service.execution;

import com.cretas.aims.ai.tool.TimeRangeFilter;
import com.cretas.aims.config.ColloquialMappings;
import com.cretas.aims.config.TimeNormalizationRules;
import com.cretas.aims.service.impl.QueryPreprocessorServiceImpl;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

import java.time.LocalDate;
import java.time.LocalDateTime;

import static org.junit.jupiter.api.Assertions.*;

class ItalianProductionPeriodContractTest {
    private static final String QUESTION = "Quanti lotti sono stati prodotti in ottobre e quanti kg in totale?";
    private static final LocalDateTime NOW = LocalDateTime.of(2026, 12, 15, 12, 0);
    private final QueryPreprocessorServiceImpl preprocessor = new QueryPreprocessorServiceImpl(
            new TimeNormalizationRules(), new ColloquialMappings(), null, null, new ObjectMapper(), null, null);

    @Test
    void bothTurnsSupplyOctoberToDispatchWithoutChangingTheItalianQuestion() {
        for (String input : new String[]{QUESTION, "10月一共生产了多少批，总产量多少公斤",
                "in ottobre", "Produzione in ottobre dopo la manutenzione"}) {
            var query = preprocessor.preprocessRulesOnly(input, NOW);
            assertTrue(query.hasTimeRange(), input);
            assertTrue(TimeRangeFilter.mentionsTime(input), input);
            assertEquals(LocalDate.of(2026, 10, 1), query.getPrimaryTimeRange().getStart().toLocalDate());
            assertEquals(LocalDate.of(2026, 10, 31), query.getPrimaryTimeRange().getEnd().toLocalDate());
            if (QUESTION.equals(input)) assertEquals(input.replace("?", ""), query.getFinalQuery());
        }
    }

    @Test
    void factoryClockDeterminesMostRecentMonthAndLeapYear() {
        var query = preprocessor.preprocessRulesOnly("Produzione in FEBBRAIO?", LocalDateTime.of(2025, 1, 1, 0, 0));
        assertTrue(TimeRangeFilter.mentionsTime(query.getOriginalInput()));
        assertEquals(LocalDate.of(2024, 2, 29), query.getPrimaryTimeRange().getEnd().toLocalDate());
    }

    @Test
    void relativeDayComparisonPreventsSingleOctoberFallback() {
        LocalDate today = LocalDate.of(2026, 12, 19);
        for (String input : new String[]{"Produzione in ottobre rispetto a oggi",
                "Rispetto a IERI, produzione in ottobre?",
                "Produzione in ottobre rispetto a domani",
                "Produzione in ottobre rispetto all'altro ieri",
                "Produzione in ottobre rispetto all'altroieri",
                "Produzione in ottobre rispetto ad avantieri",
                "Produzione in ottobre rispetto a due giorni fa",
                "Rispetto a DUE GIORNI FA, produzione in ottobre?",
                "Produzione in ottobre rispetto a tre giorni fa",
                "Rispetto a CINQUE GIORNI FA, produzione in ottobre?",
                "Produzione in ottobre rispetto a un giorno fa",
                "Produzione in ottobre rispetto a dopodomani"}) {
            assertNull(TimeRangeFilter.explicitCalendarRange(input, today), input);
            assertFalse(preprocessor.preprocessRulesOnly(input, today.atStartOfDay()).hasTimeRange(), input);
            assertFalse(TimeRangeFilter.mentionsTime(input), input);
        }
    }

    @Test
    void relativeWeekComparisonPreventsSingleOctoberFallback() {
        for (String input : new String[]{"Produzione in ottobre rispetto alla settimana scorsa",
                "Rispetto alla SCORSA SETTIMANA, produzione in ottobre?",
                "Produzione in ottobre rispetto a questa settimana",
                "Rispetto a due settimane fa, produzione in ottobre?"}) {
            assertNull(TimeRangeFilter.explicitCalendarRange(input, NOW.toLocalDate()), input);
            assertFalse(preprocessor.preprocessRulesOnly(input, NOW).hasTimeRange(), input);
            assertFalse(TimeRangeFilter.mentionsTime(input), input);
        }
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "In ottobre rispetto al primo trimestre",
            "Rispetto al SECONDO TRIMESTRE, produzione in ottobre?",
            "In ottobre rispetto al terzo trimestre",
            "Rispetto al quarto trimestre, produzione in ottobre?",
            "Produzione in ottobre rispetto al primo semestre",
            "Rispetto al SECONDO SEMESTRE, produzione in ottobre?"
    })
    void ordinalQuarterOrSemesterPreventsSingleMonthFallback(String input) {
        assertNull(TimeRangeFilter.explicitCalendarRange(input, NOW.toLocalDate()), input);
        assertFalse(preprocessor.preprocessRulesOnly(input, NOW).hasTimeRange(), input);
        assertFalse(TimeRangeFilter.mentionsTime(input), input);
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "Produzione in ottobre rispetto a lunedì scorso",
            "Rispetto allo SCORSO MARTEDÌ, produzione in ottobre?",
            "Produzione in ottobre rispetto a mercoledi prossimo",
            "Rispetto a questo giovedì, produzione in ottobre?",
            "Produzione in ottobre rispetto a venerdì precedente",
            "Produzione in ottobre rispetto a sabato passato",
            "Rispetto alla prossima domenica, produzione in ottobre?"
    })
    void relativeWeekdayPreventsSingleOctoberFallback(String input) {
        assertNull(TimeRangeFilter.explicitCalendarRange(input, NOW.toLocalDate()), input);
        assertFalse(preprocessor.preprocessRulesOnly(input, NOW).hasTimeRange(), input);
        assertFalse(TimeRangeFilter.mentionsTime(input), input);
    }

    @ParameterizedTest
    @ValueSource(strings = {"In ottobre", "Il primo lotto prodotto in ottobre"})
    void standaloneMonthAllowsNonTemporalOrdinals(String input) {
        assertNotNull(TimeRangeFilter.explicitCalendarRange(input, NOW.toLocalDate()));
        assertTrue(TimeRangeFilter.mentionsTime(input));
        var query = preprocessor.preprocessRulesOnly(input, NOW);
        assertTrue(query.hasTimeRange());
        assertEquals(LocalDate.of(2026, 10, 1), query.getPrimaryTimeRange().getStart().toLocalDate());
        assertEquals(LocalDate.of(2026, 10, 31), query.getPrimaryTimeRange().getEnd().toLocalDate());
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "Produzione in ottobre rispetto al semestre scorso",
            "Rispetto allo SCORSO SEMESTRE, produzione in ottobre?",
            "Produzione in ottobre rispetto ai semestri precedenti",
            "Rispetto agli ultimi due semestri, produzione in ottobre?",
            "Produzione in ottobre rispetto a due semestri fa",
            "Rispetto a un semestre prima, produzione in ottobre?"
    })
    void relativeSemesterPreventsSingleOctoberFallback(String input) {
        assertNull(TimeRangeFilter.explicitCalendarRange(input, NOW.toLocalDate()), input);
        assertFalse(preprocessor.preprocessRulesOnly(input, NOW).hasTimeRange(), input);
        assertFalse(TimeRangeFilter.mentionsTime(input), input);
    }

    @Test
    void relativeQuarterComparisonPreventsSingleOctoberFallback() {
        for (String input : new String[]{"Produzione in ottobre rispetto al trimestre scorso",
                "Rispetto allo SCORSO TRIMESTRE, produzione in ottobre?",
                "Produzione in ottobre rispetto a questo trimestre",
                "Produzione in ottobre rispetto ai trimestri precedenti",
                "Rispetto a due trimestri fa, produzione in ottobre?"}) {
            assertNull(TimeRangeFilter.explicitCalendarRange(input, NOW.toLocalDate()), input);
            assertFalse(preprocessor.preprocessRulesOnly(input, NOW).hasTimeRange(), input);
            assertFalse(TimeRangeFilter.mentionsTime(input), input);
        }
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "in ottobre e un giorno dopo",
            "in ottobre e una settimana dopo",
            "Rispetto a DUE GIORNI DOPO, produzione in ottobre?",
            "Rispetto a DUE SETTIMANE DOPO, produzione in ottobre?",
            "in ottobre rispetto a un mese dopo",
            "Produzione in ottobre rispetto a un mese dopo",
            "Rispetto a DUE MESI DOPO, produzione in ottobre?",
            "Produzione in ottobre rispetto a un trimestre dopo",
            "Rispetto a due semestri dopo, produzione in ottobre?",
            "Produzione in ottobre rispetto a un mese prima",
            "Rispetto a DUE MESI PRIMA, produzione in ottobre?",
            "Produzione in ottobre rispetto a un trimestre prima",
            "Rispetto a due settimane prima, produzione in ottobre?",
            "Produzione in ottobre rispetto a un giorno prima"
    })
    void relativeComparisonWithPrimaOrDopoPreventsSingleOctoberFallback(String input) {
        assertNull(TimeRangeFilter.explicitCalendarRange(input, NOW.toLocalDate()), input);
        assertFalse(preprocessor.preprocessRulesOnly(input, NOW).hasTimeRange(), input);
        assertFalse(TimeRangeFilter.mentionsTime(input), input);
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "Produzione in ottobre rispetto al giorno precedente",
            "Rispetto al GIORNO PRECEDENTE, produzione in ottobre?",
            "Produzione in ottobre rispetto ai giorni precedenti",
            "Rispetto al precedente giorno, produzione in ottobre?",
            "Produzione in ottobre rispetto al giorno successivo",
            "Produzione in ottobre rispetto agli ultimi sette giorni",
            "Rispetto agli ULTIMI TRENTA GIORNI, produzione in ottobre?",
            "Produzione in ottobre rispetto agli ultimi giorni",
            "Produzione in ottobre rispetto ai prossimi due giorni"
    })
    void relativeDayWindowPreventsSingleOctoberFallback(String input) {
        assertNull(TimeRangeFilter.explicitCalendarRange(input, NOW.toLocalDate()), input);
        assertFalse(preprocessor.preprocessRulesOnly(input, NOW).hasTimeRange(), input);
        assertFalse(TimeRangeFilter.mentionsTime(input), input);
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "Produzione in ottobre rispetto agli ultimi due mesi",
            "Rispetto ai PROSSIMI TRE TRIMESTRI, produzione in ottobre?",
            "Produzione in ottobre rispetto alle ultime quattro settimane"
    })
    void countedRelativeWindowPreventsSingleOctoberFallback(String input) {
        assertNull(TimeRangeFilter.explicitCalendarRange(input, NOW.toLocalDate()), input);
        assertFalse(preprocessor.preprocessRulesOnly(input, NOW).hasTimeRange(), input);
        assertFalse(TimeRangeFilter.mentionsTime(input), input);
    }

    @ParameterizedTest
    @ValueSource(strings = {
            "Produzione in ottobre rispetto alle ultime due ore",
            "Rispetto alle ULTIME DUE ORE, produzione in ottobre?"
    })
    void countedRelativeHourWindowPreventsSingleOctoberFallback(String input) {
        assertNull(TimeRangeFilter.explicitCalendarRange(input, NOW.toLocalDate()), input);
        assertFalse(preprocessor.preprocessRulesOnly(input, NOW).hasTimeRange(), input);
        assertFalse(TimeRangeFilter.mentionsTime(input), input);
    }

    @Test
    void relativeMonthComparisonPreventsSingleOctoberFallback() {
        for (String input : new String[]{"Produzione in ottobre rispetto al mese scorso",
                "Rispetto allo scorso MESE, produzione in ottobre?",
                "Produzione in ottobre rispetto a questo mese",
                "Produzione in ottobre rispetto ai mesi precedenti",
                "Produzione in ottobre rispetto a due mesi fa",
                "Rispetto a un MESE FA, produzione in ottobre?"}) {
            assertFalse(preprocessor.preprocessRulesOnly(input, NOW).hasTimeRange(), input);
            assertFalse(TimeRangeFilter.mentionsTime(input), input);
        }
        String single = "Produzione in ottobre";
        var query = preprocessor.preprocessRulesOnly(single, NOW);
        assertTrue(TimeRangeFilter.mentionsTime(single));
        assertEquals(LocalDate.of(2026, 10, 1), query.getPrimaryTimeRange().getStart().toLocalDate());
        assertEquals(LocalDate.of(2026, 10, 31), query.getPrimaryTimeRange().getEnd().toLocalDate());
    }

    @Test
    void pluralYearsPreventMostRecentOctoberFallback() {
        for (String input : new String[]{"Due anni fa quanti lotti sono stati prodotti in ottobre?",
                "Produzione in ottobre, due ANNI fa?"}) {
            assertFalse(preprocessor.preprocessRulesOnly(input, NOW).hasTimeRange(), input);
            assertFalse(TimeRangeFilter.mentionsTime(input), input);
        }
    }

    @Test
    void yearBeforeMonthPreventsMostRecentOctoberFallback() {
        for (String input : new String[]{"L'anno scorso quanti lotti sono stati prodotti in ottobre?",
                "Lo scorso anno, quanti lotti sono stati prodotti in ottobre?",
                "L’ANNO PROSSIMO, produzione in ottobre?"}) {
            assertFalse(preprocessor.preprocessRulesOnly(input, NOW).hasTimeRange(), input);
            assertFalse(TimeRangeFilter.mentionsTime(input), input);
        }
    }

    @Test
    void doesNotInferASingleMonthFromNamesSubstringsOrComparisons() {
        for (String input : new String[]{"Cliente Ottobre", "in ottobrefest", "in ottobre e novembre", "in ottobre scorso",
                QUESTION.replace("in ottobre", "in ottobre dello scorso anno")}) {
            assertFalse(TimeRangeFilter.mentionsTime(input), input);
            assertFalse(preprocessor.preprocessRulesOnly(input, NOW).hasTimeRange(), input);
        }
    }
}
