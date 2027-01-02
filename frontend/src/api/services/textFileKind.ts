export type TextFileKind = 'data' | 'preAnnotation';

function isTextPreAnnotationRow(value: unknown): boolean {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    return false;
  }

  const row = value as Record<string, unknown>;
  const sampleName = row.sample_name || row.file_name;

  return (
    typeof row.text === 'undefined' &&
    typeof sampleName === 'string' &&
    sampleName.length > 0 &&
    !!row.annotations &&
    typeof row.annotations === 'object' &&
    !Array.isArray(row.annotations)
  );
}

/**
 * JSONL is used by both text datasets and pre-annotations. Inspect its rows so
 * selecting the dataset button does not send a pre-annotation to dataset import.
 */
export async function detectTextFileKind(file: File): Promise<TextFileKind> {
  if (!file.name.toLowerCase().endsWith('.jsonl')) {
    return 'data';
  }

  try {
    const lines = (await file.text())
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean);

    if (!lines.length) {
      return 'data';
    }

    const rows = lines.map((line, index) => JSON.parse(index === 0 ? line.replace(/^\uFEFF/, '') : line));
    return rows.every(isTextPreAnnotationRow) ? 'preAnnotation' : 'data';
  } catch {
    return 'data';
  }
}
