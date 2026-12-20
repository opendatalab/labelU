import assert from 'node:assert/strict';
import test from 'node:test';

import { detectTextFileKind } from './textFileKind';

function jsonlFile(contents: string, name = 'upload.jsonl'): File {
  return new File([contents], name, { type: 'application/jsonl' });
}

test('routes a current text pre-annotation JSONL away from dataset import', async () => {
  const file = jsonlFile(
    '{"sample_name":"t00000056-000001.txt","annotations":{"textTool":{"toolName":"textTool","result":[]}}}\n',
  );

  assert.equal(await detectTextFileKind(file), 'preAnnotation');
});

test('recognizes legacy file_name pre-annotation rows', async () => {
  const file = jsonlFile('{"file_name":"sample.txt","annotations":{"textTool":{"result":[]}}}\n');

  assert.equal(await detectTextFileKind(file), 'preAnnotation');
});

test('keeps dataset rows with inline annotations on the dataset import path', async () => {
  const file = jsonlFile(
    '{"sample_name":"sample.txt","text":" refund ","annotations":{"textTool":{"result":[]}}}\n',
  );

  assert.equal(await detectTextFileKind(file), 'data');
});

test('keeps malformed JSONL on the dataset path so dataset validation reports it', async () => {
  const file = jsonlFile('{not-json}\n');

  assert.equal(await detectTextFileKind(file), 'data');
});

test('does not parse plain text datasets as JSONL', async () => {
  const file = new File(['{"sample_name":"sample.txt","annotations":{}}'], 'notes.txt', { type: 'text/plain' });

  assert.equal(await detectTextFileKind(file), 'data');
});
