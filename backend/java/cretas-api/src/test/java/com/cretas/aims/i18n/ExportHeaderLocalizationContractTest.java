package com.cretas.aims.i18n;

import com.alibaba.excel.annotation.ExcelProperty;
import com.cretas.aims.dto.customer.CustomerExportDTO;
import com.cretas.aims.dto.material.MaterialBatchExportDTO;
import com.cretas.aims.dto.production.ProductionPlanImportDTO;
import com.cretas.aims.repository.CustomerRepository;
import com.cretas.aims.repository.MaterialBatchRepository;
import com.cretas.aims.repository.ProductionPlanRepository;
import com.cretas.aims.service.impl.CustomerServiceImpl;
import com.cretas.aims.service.impl.MaterialBatchServiceImpl;
import com.cretas.aims.service.impl.ProductionPlanServiceImpl;
import com.cretas.aims.utils.ExcelUtil;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.context.i18n.LocaleContextHolder;
import org.springframework.data.domain.Page;
import org.springframework.test.util.ReflectionTestUtils;

import java.io.ByteArrayInputStream;
import java.util.Locale;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;

class ExportHeaderLocalizationContractTest {
    @ParameterizedTest
    @CsvSource({"zh-CN,生产计划,客户列表,库存报表", "en-US,Production plans,Customers,Inventory report",
            "it-IT,Piani di produzione,Clienti,Report inventario"})
    void serviceExports(String lang, String plans, String customers, String inventory) throws Exception {
        var previous = LocaleContextHolder.getLocaleContext();
        try {
            LocaleContextHolder.setLocale(Locale.forLanguageTag(lang));
            var plan = service(ProductionPlanServiceImpl.class, "productionPlanRepository", mock(ProductionPlanRepository.class));
            var customer = service(CustomerServiceImpl.class, "customerRepository", mock(CustomerRepository.class));
            ReflectionTestUtils.setField(customer, "customerMapper", mock(com.cretas.aims.mapper.CustomerMapper.class));
            var repo = mock(MaterialBatchRepository.class);
            when(repo.findByFactoryId(eq("F"), any())).thenReturn(Page.empty());
            var batch = service(MaterialBatchServiceImpl.class, "materialBatchRepository", repo);
            check(plan.exportProductionPlans("F", null, null, false), plans, ProductionPlanImportDTO.class, lang);
            for (boolean mask : new boolean[]{true, false}) {
                check(customer.exportCustomerList("F", mask), customers, CustomerExportDTO.class, lang);
                check(batch.exportInventoryReport("F", null, null, mask), inventory, MaterialBatchExportDTO.class, lang);
            }
        } finally {
            LocaleContextHolder.setLocaleContext(previous);
        }
    }

    private <T> T service(Class<T> type, String field, Object repository) {
        T instance = mock(type, CALLS_REAL_METHODS);
        ReflectionTestUtils.setField(instance, field, repository);
        ReflectionTestUtils.setField(instance, "excelUtil", new ExcelUtil());
        return instance;
    }

    private void check(byte[] bytes, String name, Class<?> dto, String lang) throws Exception {
        try (var book = new XSSFWorkbook(new ByteArrayInputStream(bytes))) {
            assertThat(book.getSheetName(0)).isEqualTo(name);
            var row = book.getSheetAt(0).getRow(0);
            int count = 0;
            for (var field : dto.getDeclaredFields()) {
                var column = field.getAnnotation(ExcelProperty.class);
                if (column == null) continue;
                count++;
                var label = row.getCell(column.index()).getStringCellValue();
                if ("zh-CN".equals(lang)) assertThat(label).isEqualTo(column.value()[0]);
                else assertThat(label).isNotBlank().doesNotContainPattern("\\p{IsHan}");
            }
            assertThat(row.getPhysicalNumberOfCells()).isEqualTo(count);
        }
    }
}
