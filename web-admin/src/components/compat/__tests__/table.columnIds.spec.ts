import { mount } from '@vue/test-utils';
import { defineComponent, h } from 'vue';
import { describe, expect, it } from 'vitest';
import CompatTable from '../CompatTable.vue';
import { CompatTableColumn } from '../table';

const CaptureSurface = defineComponent({
  name: 'CompatTableSurface',
  props: {
    data: { type: Array, default: () => [] },
    columns: { type: Array, default: () => [] },
  },
  setup(props) {
    return () => {
      const cols = props.columns as Array<{
        id: string;
        header: () => unknown;
        accessorFn: (row: object) => unknown;
        cell: (ctx: { row: { original: object; index: number; id: string }; getValue: () => unknown }) => unknown;
      }>;
      const rows = props.data as Array<Record<string, unknown>>;
      return h('table', [
        h('thead', h('tr', cols.map(col => h('th', { 'data-col-id': col.id }, String(col.header()))))),
        h('tbody', rows.map((row, rowIndex) =>
          h('tr', cols.map(col => {
            const val = col.accessorFn(row);
            const rendered = col.cell({ row: { original: row, index: rowIndex, id: String(rowIndex) }, getValue: () => val });
            return h('td', { 'data-col-id': col.id }, rendered as never);
          })),
        )),
      ]);
    };
  },
});

describe('CompatTable column IDs with sibling v-if columns', () => {
  it('assigns unique column IDs so quantity and unit are never overwritten by v-if tax/subtotal columns', () => {
    const Wrapper = defineComponent({
      components: { CompatTable, CompatTableColumn },
      data: () => ({
        canViewPrice: true,
        items: [
          { materialName: '海天草菇老抽', specification: '13.9kg/箱', quantity: 1, unit: '箱', unitPrice: 100, taxRate: 13 },
          { materialName: '白砂糖', specification: '50kg/袋', quantity: 3, unit: '箱', unitPrice: 200, taxRate: 13 },
          { materialName: '食用盐', specification: '25kg/箱', quantity: 6, unit: '箱', unitPrice: 50, taxRate: 13 },
        ],
      }),
      template: `
        <CompatTable :data="items">
          <CompatTableColumn prop="materialName" label="原材料" />
          <CompatTableColumn prop="specification" label="规格" />
          <CompatTableColumn prop="quantity" label="采购数量" />
          <CompatTableColumn prop="unit" label="单位" />
          <CompatTableColumn v-if="canViewPrice" prop="unitPrice" label="未税单价">
            <template #default="{ row }">{{ row.unitPrice }}</template>
          </CompatTableColumn>
          <CompatTableColumn v-if="canViewPrice" label="含税单价">
            <template #default="{ row }">{{ (row.unitPrice * 1.13).toFixed(2) }}</template>
          </CompatTableColumn>
          <CompatTableColumn v-if="canViewPrice" prop="taxRate" label="税率">
            <template #default="{ row }">{{ row.taxRate }}%</template>
          </CompatTableColumn>
          <CompatTableColumn v-if="canViewPrice" label="未税小计">
            <template #default="{ row }">{{ row.unitPrice * row.quantity }}</template>
          </CompatTableColumn>
        </CompatTable>
      `,
    });

    const wrapper = mount(Wrapper, {
      global: {
        stubs: { CompatTableSurface: CaptureSurface },
      },
    });

    const headers = wrapper.findAll('thead th');
    const ids = headers.map(th => th.attributes('data-col-id'));
    expect(new Set(ids).size).toBe(headers.length);
    expect(headers.map(th => th.text())).toEqual([
      '原材料', '规格', '采购数量', '单位', '未税单价', '含税单价', '税率', '未税小计',
    ]);

    const bodyRows = wrapper.findAll('tbody tr');
    expect(bodyRows).toHaveLength(3);
    expect(bodyRows.map(tr => tr.findAll('td')[2].text())).toEqual(['1', '3', '6']);
    expect(bodyRows.map(tr => tr.findAll('td')[3].text())).toEqual(['箱', '箱', '箱']);
    expect(bodyRows.map(tr => tr.findAll('td')[6].text())).toEqual(['13%', '13%', '13%']);
  });
});
