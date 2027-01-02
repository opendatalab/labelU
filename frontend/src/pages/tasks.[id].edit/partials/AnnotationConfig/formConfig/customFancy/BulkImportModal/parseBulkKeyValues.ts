export interface BulkKeyValue {
  key: string;
  value: string;
}

export type BulkParseErrorCode = 'bulkLabelInvalidLine' | 'bulkLabelDuplicate';

export interface BulkParseResult {
  labels: BulkKeyValue[];
  error?: string;
  errorCode?: BulkParseErrorCode;
  line?: number;
  value?: string;
}

export type BulkTranslateFn = (key: string, options?: Record<string, unknown>) => string | null | undefined;

const COMMA_PATTERN = /[,，]/;

function formatError(
  errorCode: BulkParseErrorCode,
  line: number,
  t?: BulkTranslateFn,
  value?: string,
): string {
  if (!t) {
    return value ? `${errorCode}:${line}:${value}` : `${errorCode}:${line}`;
  }
  const translated = t(errorCode, value !== undefined ? { line, value } : { line });
  return translated ? String(translated) : errorCode;
}

/**
 * Parse pasted lines into `{ key, value }` entries with unambiguous delimiter precedence:
 * 1. Split lines on CRLF / CR / LF and skip blank lines.
 * 2. Tab priority: if a line contains `\t`, split strictly on `\t` (preserving commas inside names).
 * 3. Comma fallback: otherwise if a line contains `,` or `，`, split on `/[,，]/`.
 * 4. Validate 1-2 columns (tolerating an empty trailing 2nd column like `"Bus\t"`, `"Bus,"`, `"Bus，"`),
 *    reject empty 1st column or >2 columns, and reject duplicates against `existingValues` or earlier lines.
 * 5. On any error, return `labels: []` so callers never display a misleading partial count.
 */
export function parseBulkKeyValues(
  rawText: string,
  existingValues: Iterable<string> = [],
  t?: BulkTranslateFn,
): BulkParseResult {
  const taken = new Set<string>();
  for (const val of existingValues) {
    if (val) {
      taken.add(val);
    }
  }

  const labels: BulkKeyValue[] = [];
  const lines = rawText.split(/\r\n?|\n/);

  for (let index = 0; index < lines.length; index += 1) {
    const rawLine = lines[index];
    if (!rawLine.trim()) {
      continue;
    }

    const lineNumber = index + 1;
    let rawColumns: string[];
    if (rawLine.includes('\t')) {
      rawColumns = rawLine.split('\t');
    } else if (COMMA_PATTERN.test(rawLine)) {
      rawColumns = rawLine.split(COMMA_PATTERN);
    } else {
      rawColumns = [rawLine];
    }

    const columns = rawColumns.map((column) => column.trim());
    if (columns.length > 2) {
      return {
        labels: [],
        error: formatError('bulkLabelInvalidLine', lineNumber, t),
        errorCode: 'bulkLabelInvalidLine',
        line: lineNumber,
      };
    }

    const key = columns[0];
    if (!key) {
      return {
        labels: [],
        error: formatError('bulkLabelInvalidLine', lineNumber, t),
        errorCode: 'bulkLabelInvalidLine',
        line: lineNumber,
      };
    }

    const value = columns.length === 2 && columns[1] ? columns[1] : key;
    if (taken.has(value)) {
      return {
        labels: [],
        error: formatError('bulkLabelDuplicate', lineNumber, t, value),
        errorCode: 'bulkLabelDuplicate',
        line: lineNumber,
        value,
      };
    }

    taken.add(value);
    labels.push({ key, value });
  }

  return { labels };
}
