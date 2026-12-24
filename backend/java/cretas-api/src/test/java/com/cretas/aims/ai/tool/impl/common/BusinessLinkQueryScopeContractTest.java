package com.cretas.aims.ai.tool.impl.common;

import com.cretas.aims.ai.tool.ToolRbacGuard;
import com.cretas.aims.entity.common.BusinessLink;
import com.cretas.aims.entity.inventory.SalesOrder;
import com.cretas.aims.exception.BusinessException;
import com.cretas.aims.repository.inventory.SalesOrderRepository;
import com.cretas.aims.security.BusinessRowScope;
import com.cretas.aims.service.LinkArrayService;
import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;
import java.util.*;
import static org.assertj.core.api.Assertions.*;
import static org.mockito.Mockito.*;

class BusinessLinkQueryScopeContractTest {
    @Test void bothEndsMustBeReadableInTheSameFactory() throws Exception {
        var tool = new BusinessLinkQueryTool();
        var roles = mock(ToolRbacGuard.class);
        var scope = mock(BusinessRowScope.class);
        var sales = mock(SalesOrderRepository.class);
        var links = mock(LinkArrayService.class);
        ReflectionTestUtils.setField(tool, "rbacGuard", roles);
        ReflectionTestUtils.setField(tool, "businessRowScope", scope);
        ReflectionTestUtils.setField(tool, "sales", sales);
        ReflectionTestUtils.setField(tool, "linkArrayService", links);
        Map<String,Object> ctx = Map.of("factoryId","F1","userId",7L);
        Map<String,Object> params = Map.of("ownerType","SALES_ORDER","ownerId","S1");
        when(roles.roleOf(ctx)).thenReturn("sales_manager");
        when(roles.hasAnyPermission(ctx,"sales:read","sales:read_write")).thenReturn(true);
        when(scope.recordAccessForExecution("F1",7L,"sales_manager"))
                .thenReturn(new BusinessRowScope.RecordAccess(List.of(7L),"sales_manager",true));
        var mine = new SalesOrder();
        mine.setCreatedBy(7L);
        var other = new SalesOrder();
        other.setCreatedBy(8L);
        when(sales.findByIdAndFactoryId("S1","F1")).thenReturn(Optional.of(mine));
        when(sales.findByIdAndFactoryId("S2","F1")).thenReturn(Optional.of(other));
        var visible = link("F1","SALES_ORDER","S1");
        when(links.getOutboundLinks("F1","SALES_ORDER","S1")).thenReturn(List.of(visible,
                link("F2","SALES_ORDER","S1"), link("F1","SALES_ORDER","S2"), link("F1","PURCHASE_ORDER","P1")));
        var data = (Map<?,?>) tool.doExecute("F1",params,ctx).get("data");
        assertThat(data.get("outbound")).isEqualTo(List.of(visible));
        assertThat(data.get("outboundCount")).isEqualTo(1);
        assertThatThrownBy(() -> tool.doExecute("F2",params,ctx)).isInstanceOf(BusinessException.class);
        assertThatThrownBy(() -> tool.doExecute("F1",Map.of("ownerType","SALES_ORDER","ownerId","S2"),ctx))
                .isInstanceOf(BusinessException.class);
    }

    private BusinessLink link(String factory, String type, String id) {
        var link = new BusinessLink();
        link.setFactoryId(factory);
        link.setTargetType(type);
        link.setTargetId(id);
        return link;
    }
}
