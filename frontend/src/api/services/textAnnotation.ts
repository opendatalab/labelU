import request from '../request';

/** 从已上传的数据集附件导入文本样本（.txt/.jsonl/.xlsx） */
export async function importTextDataset(taskId: number, attachmentId: number) {
  return request.post(`/v1/tasks/${taskId}/samples/import-text`, {
    attachment_id: attachmentId,
  });
}

/** 触发浏览器下载 blob */
export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

/** 生成样例数据集文件（客户端生成，无需后端） */
export function buildSampleDataFile(): Blob {
  const rows = [
    JSON.stringify({ text: '怎么申请退款？' }),
    JSON.stringify({ text: '你们支持哪些支付方式？' }),
  ];

  return new Blob(['\uFEFF' + rows.join('\n') + '\n'], { type: 'application/jsonl' });
}

/** 生成样例预标注文件（客户端生成，无需后端） */
export function buildSamplePreAnnotationFile(sampleName: string): Blob {
  const rows = [
    JSON.stringify({
      sample_name: sampleName,
      annotations: {
        tagTool: { toolName: 'tagTool', result: [{ id: 'tag-1', type: 'tag', value: { scene: ['after'] } }] },
        textTool: {
          toolName: 'textTool',
          result: [{ id: 'text-1', type: 'text', value: { response: '您好，在订单页申请即可' } }],
        },
      },
    }),
  ];

  return new Blob([rows.join('\n') + '\n'], { type: 'application/jsonl' });
}
