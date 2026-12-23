import {
  fifoPreview,
  shortfallOf,
  validateQty,
  canSubmitRows,
  buildActualQuantities,
} from '../../../screens/warehouse/outbound/warehouseDeliveryConfirm.logic';

import React from 'react';
import { render } from '@testing-library/react-native';
import { WHDeliveryConfirmScreen } from '../../../screens/warehouse/outbound/WHDeliveryConfirmScreen';
import { salesDeliveryBatchAllocationApiClient } from '../../../services/api/salesDeliveryBatchAllocationApiClient';

jest.mock('@react-navigation/native', () => ({
  useRoute: () => ({ params: { deliveryId: 'D1' } }), useNavigation: () => ({}),
}));
jest.mock('../../../services/api/warehouseDeliveryApiClient', () => ({
  warehouseDeliveryApiClient: {
    getDeliveryDetail: async () => ({ success: true, data: {
      status: 'PENDING', items: [{ id: 'I1', productTypeId: 'P1', deliveredQuantity: 5, unit: 'kg' }],
    } }),
  },
}));
jest.mock('../../../services/api/salesDeliveryBatchAllocationApiClient', () => ({
  salesDeliveryBatchAllocationApiClient: { recommendFifo: jest.fn() },
}));
jest.mock('../../../screens/warehouse/warehouseList.logic', () => ({ isConfirmableDeliveryStatus: () => true }));
jest.mock('../../../components/warehouse/FinishedGoodsNotice', () => ({ ReleaseLinks: 'ReleaseLinks' }));
jest.mock('../../../components/common/MissingRouteParams', () => ({ MissingRouteParams: 'MissingRouteParams' }));
jest.mock('../../../utils/errorHandler', () => ({ handleError: jest.fn() }));

describe('FIFO preview', () => {
  const skippedHolds = [{ message: 'Batch A unknown.', hint: 'Check unit.' }];
  const batch = { batchId: 'B', batchNumber: 'B1', recommendedQuantity: 2 };
  it.each(['Reserved X', 'Reserved Y', '   ', ' Batch A unknown. Check unit. ', undefined])(
    'renders the stock restriction alongside diagnostics: %s', async actionHint => {
      const heldBatches = [{ batchNumber: 'H1' }];
      (salesDeliveryBatchAllocationApiClient.recommendFifo as jest.Mock).mockResolvedValueOnce({
        data: [{ ...batch, skippedHolds }], actionHint, heldBatches,
      });
      const page = render(React.createElement(WHDeliveryConfirmScreen));
      const box = await page.findByTestId('wh-hold-notice-I1');
      expect(page.getByText(/B1 2 kg/)).toBeTruthy();
      expect(page.getByText('Batch A unknown. Check unit.')).toBeTruthy();
      expect(page.queryAllByText(/^Reserved/).map(node => node.props.children))
        .toEqual(actionHint?.trim().startsWith('Reserved') ? [actionHint.trim()] : []);
      expect(box.findAll((node: { props: { rows?: unknown } }) => node.props.rows === heldBatches)).toHaveLength(1);
      expect(page.queryByTestId('wh-shortfall-I1')).toBeNull();
      expect(page.queryByTestId('wh-shortfall-go-transfer-I1')).toBeNull();
    },
  );
  it('keeps diagnostics alone when there are no picks', async () => {
    (salesDeliveryBatchAllocationApiClient.recommendFifo as jest.Mock).mockResolvedValueOnce({
      data: [{ skippedHolds }], actionHint: 'Reserved X',
    });
    const page = render(React.createElement(WHDeliveryConfirmScreen));
    await page.findByTestId('wh-hold-notice-I1');
    expect(page.getByText('Batch A unknown. Check unit.')).toBeTruthy();
    expect(page.getByText('Reserved X')).toBeTruthy();
    expect(page.queryByTestId('wh-shortfall-I1')).toBeNull();
  });
  it('keeps the transfer action and hint for a real shortage', async () => {
    (salesDeliveryBatchAllocationApiClient.recommendFifo as jest.Mock).mockResolvedValueOnce({
      data: [batch], actionHint: 'Reserved X',
    });
    const page = render(React.createElement(WHDeliveryConfirmScreen));
    await page.findByTestId('wh-shortfall-I1');
    expect(page.getByText(/还差约 3 kg/)).toBeTruthy();
    expect(page.getByText('Reserved X')).toBeTruthy();
    expect(page.getByTestId('wh-shortfall-go-transfer-I1')).toBeTruthy();
    expect(page.queryByTestId('wh-hold-notice-I1')).toBeNull();
  });
  it('explains uncertain holds instead of reporting a shortage of five', () => {
    expect(fifoPreview([{ skippedHolds }], shortfallOf(5, []))).toEqual({
      holdNotice: 'Batch A unknown. Check unit.', shortfallQty: undefined,
    });
  });
  it('retains the two confirmed units without claiming three are missing', () => {
    const preview = fifoPreview([{ ...batch, skippedHolds }], shortfallOf(5, [{ qty: 2 }]));
    expect(preview.holdNotice).toBe('Batch A unknown. Check unit.');
    expect(preview.shortfallQty).toBeUndefined();
  });
  it('still reports a real shortage and accepts sufficient stock', () => {
    expect(fifoPreview([batch], shortfallOf(5, [{ qty: 2 }])).shortfallQty).toBe(3);
    expect(fifoPreview([batch], shortfallOf(2, [{ qty: 2 }])).shortfallQty).toBeUndefined();
  });
});

describe('warehouseDeliveryConfirm.logic (防呆 Rule 1: 实发不超计划)', () => {
  describe('validateQty', () => {
    it('accepts actual == planned', () => {
      expect(validateQty('100', 100)).toBeNull();
    });
    it('accepts actual < planned', () => {
      expect(validateQty('80', 100)).toBeNull();
    });
    it('rejects over-ship (actual > planned) — Rule 1', () => {
      expect(validateQty('130', 100)).toBe('不能超过计划 100');
    });
    it('rejects negative', () => {
      expect(validateQty('-5', 100)).toBe('不能为负');
    });
    it('rejects empty', () => {
      expect(validateQty('', 100)).toBe('不能为空');
    });
    it('rejects non-numeric', () => {
      expect(validateQty('abc', 100)).toBe('请输入数字');
    });
  });

  describe('canSubmitRows', () => {
    it('false when empty', () => {
      expect(canSubmitRows([])).toBe(false);
    });
    it('false when any row over-ships', () => {
      expect(
        canSubmitRows([
          { id: '1', plannedQty: 100, actualQtyText: '100' },
          { id: '2', plannedQty: 50, actualQtyText: '60' }, // over
        ]),
      ).toBe(false);
    });
    it('true when all rows valid', () => {
      expect(
        canSubmitRows([
          { id: '1', plannedQty: 100, actualQtyText: '100' },
          { id: '2', plannedQty: 50, actualQtyText: '40' },
        ]),
      ).toBe(true);
    });
  });

  describe('buildActualQuantities', () => {
    it('maps row id → numeric actual qty', () => {
      expect(
        buildActualQuantities([
          { id: '51', plannedQty: 100, actualQtyText: '80' },
          { id: '52', plannedQty: 50, actualQtyText: '50' },
        ]),
      ).toEqual({ '51': 80, '52': 50 });
    });
    it('skips rows without id', () => {
      expect(buildActualQuantities([{ id: '', plannedQty: 10, actualQtyText: '10' }])).toEqual({});
    });
  });
});
