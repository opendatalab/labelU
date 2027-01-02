import assert from 'node:assert/strict';
import { describe, it } from 'node:test';

import { parseBulkKeyValues } from './parseBulkKeyValues';

const mockT = (key: string, opts?: Record<string, unknown>) =>
  `${key}(line=${opts?.line ?? ''}${opts?.value !== undefined ? `,value=${opts.value}` : ''})`;

describe('parseBulkKeyValues', () => {
  it('parses single-column lines, trims outer whitespace, and ignores blank lines and CRLF', () => {
    const res = parseBulkKeyValues('  Bus  \r\n\r\n  Pedestrian \n   \t  \nTraffic Sign\rBicycle', [], mockT);
    assert.equal(res.error, undefined);
    assert.deepEqual(res.labels, [
      { key: 'Bus', value: 'Bus' },
      { key: 'Pedestrian', value: 'Pedestrian' },
      { key: 'Traffic Sign', value: 'Traffic Sign' },
      { key: 'Bicycle', value: 'Bicycle' },
    ]);
  });

  it('parses tab-separated two-column rows', () => {
    const res = parseBulkKeyValues('Bus\tbus\n  Traffic Light \t traffic_light ', [], mockT);
    assert.equal(res.error, undefined);
    assert.deepEqual(res.labels, [
      { key: 'Bus', value: 'bus' },
      { key: 'Traffic Light', value: 'traffic_light' },
    ]);
  });

  it('parses ASCII comma and Chinese full-width comma delimiters', () => {
    const res = parseBulkKeyValues('Bus,bus\nTruck , truck\n公交车，bus_cn\n行人 ， pedestrian_cn', [], mockT);
    assert.equal(res.error, undefined);
    assert.deepEqual(res.labels, [
      { key: 'Bus', value: 'bus' },
      { key: 'Truck', value: 'truck' },
      { key: '公交车', value: 'bus_cn' },
      { key: '行人', value: 'pedestrian_cn' },
    ]);
  });

  it('gives Tab strict priority over ASCII and Chinese commas so commas inside names stay intact', () => {
    const res = parseBulkKeyValues(
      'Sedan, SUV\tcar\n轿车，越野车\tvehicle\nBus, Coach, Van\t',
      [],
      mockT,
    );
    assert.equal(res.error, undefined);
    assert.deepEqual(res.labels, [
      { key: 'Sedan, SUV', value: 'car' },
      { key: '轿车，越野车', value: 'vehicle' },
      { key: 'Bus, Coach, Van', value: 'Bus, Coach, Van' },
    ]);
  });

  it('handles mixed delimiters across lines in a single paste', () => {
    const res = parseBulkKeyValues('Bus\tbus\nTruck,truck\n行人，pedestrian\nBicycle', [], mockT);
    assert.equal(res.error, undefined);
    assert.deepEqual(res.labels, [
      { key: 'Bus', value: 'bus' },
      { key: 'Truck', value: 'truck' },
      { key: '行人', value: 'pedestrian' },
      { key: 'Bicycle', value: 'Bicycle' },
    ]);
  });

  it('tolerates trailing empty 2nd column for tab, ASCII comma, and Chinese comma', () => {
    const res = parseBulkKeyValues('Bus\t\nTruck,\n行人，\n  Van  ,   ', [], mockT);
    assert.equal(res.error, undefined);
    assert.deepEqual(res.labels, [
      { key: 'Bus', value: 'Bus' },
      { key: 'Truck', value: 'Truck' },
      { key: '行人', value: '行人' },
      { key: 'Van', value: 'Van' },
    ]);
  });

  it('rejects empty 1st column across all delimiters with line number and zero partial labels', () => {
    for (const badLine of ['\tbus', ',bus', '，bus', ' , bus']) {
      const res = parseBulkKeyValues(`Valid\tvalid\n${badLine}`, [], mockT);
      assert.deepEqual(res.labels, []);
      assert.equal(res.errorCode, 'bulkLabelInvalidLine');
      assert.equal(res.line, 2);
      assert.equal(res.error, 'bulkLabelInvalidLine(line=2)');
    }
  });

  it('rejects lines with more than 2 columns across tab and comma delimiters with zero partial labels', () => {
    for (const badLine of ['A\tB\tC', 'A,B,C', 'A，B，C', 'A,B，C', 'Bus\tbus\t', 'Bus,bus,']) {
      const res = parseBulkKeyValues(`First\tfirst\n\n${badLine}`, [], mockT);
      assert.deepEqual(res.labels, []);
      assert.equal(res.errorCode, 'bulkLabelInvalidLine');
      assert.equal(res.line, 3);
      assert.equal(res.error, 'bulkLabelInvalidLine(line=3)');
    }
  });

  it('rejects duplicate values within the same paste and returns zero partial labels', () => {
    const res = parseBulkKeyValues('Bus\tbus\nCoach,bus', [], mockT);
    assert.deepEqual(res.labels, []);
    assert.equal(res.errorCode, 'bulkLabelDuplicate');
    assert.equal(res.line, 2);
    assert.equal(res.value, 'bus');
    assert.equal(res.error, 'bulkLabelDuplicate(line=2,value=bus)');

    const resSingleCollide = parseBulkKeyValues('car\nSedan，car', [], mockT);
    assert.deepEqual(resSingleCollide.labels, []);
    assert.equal(resSingleCollide.errorCode, 'bulkLabelDuplicate');
    assert.equal(resSingleCollide.line, 2);
    assert.equal(resSingleCollide.value, 'car');
  });

  it('rejects conflicts with existing values while ignoring empty strings in existingValues', () => {
    const res = parseBulkKeyValues('Bus\tbus\nSedan,vehicle', ['', 'vehicle'], mockT);
    assert.deepEqual(res.labels, []);
    assert.equal(res.errorCode, 'bulkLabelDuplicate');
    assert.equal(res.line, 2);
    assert.equal(res.value, 'vehicle');
  });

  it('returns empty labels without error for empty or whitespace-only input', () => {
    const res = parseBulkKeyValues('   \n\t\r\n  ', ['existing'], mockT);
    assert.equal(res.error, undefined);
    assert.deepEqual(res.labels, []);
  });
});
