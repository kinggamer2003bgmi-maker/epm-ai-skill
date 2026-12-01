export function formDataWindow(grid, { maxRows = 50, maxColumns = 50, resultSelection } = {}) {
  if (!grid || typeof grid !== 'object') return grid;
  const rowCount = Array.isArray(grid.rows) ? grid.rows.length : 0;
  const columnCount = Array.isArray(grid.columns) && Array.isArray(grid.columns[0]) ? grid.columns[0].length : 0;
  if (!resultSelection) {
    const takeRows = maxRows === 0 ? rowCount : Math.min(maxRows, rowCount);
    const takeColumns = maxColumns === 0 ? columnCount : Math.min(maxColumns, columnCount);
    const result = { ...grid };
    if (Array.isArray(grid.columns)) result.columns = grid.columns.map(layer => Array.isArray(layer) ? layer.slice(0, takeColumns) : layer);
    if (Array.isArray(grid.rows)) result.rows = grid.rows.slice(0, takeRows).map(row => ({ ...row,
      ...(Array.isArray(row.data) ? { data: row.data.slice(0, takeColumns) } : {}) }));
    return { rowCount, columnCount, returnedRows: takeRows, returnedColumns: takeColumns,
      truncated: takeRows !== rowCount || takeColumns !== columnCount, grid: result };
  }
  // Only project documented axes; leave unfamiliar parallel metadata layouts untouched.
  if (resultSelection && (Object.entries(grid).some(([key, value]) => Array.isArray(value) && !['pov', 'rows', 'columns'].includes(key))
    || !Array.isArray(grid.columns) || grid.columns.some(layer => !Array.isArray(layer) || layer.length !== columnCount)
    || !Array.isArray(grid.rows) || grid.rows.some(row => !Array.isArray(row.headers)
      || Object.entries(row).some(([key, value]) => Array.isArray(value) && !['headers', 'data'].includes(key))))) {
    return { ...formDataWindow(grid, { maxRows, maxColumns }), selection: { mode: 'CLIENT_EXACT_HEADERS',
      status: 'UNSUPPORTED_LAYOUT', applied: false } };
  }
  const rowHeaders = Array.isArray(grid.rows) ? grid.rows.map(row => row.headers) : [];
  const rowLengths = new Set(rowHeaders.filter(Array.isArray).map(tuple => tuple.length));
  const rowTupleLength = rowLengths.size === 1 ? [...rowLengths][0] : undefined;
  const columnTupleLength = Array.isArray(grid.columns) && grid.columns.length ? grid.columns.length : undefined;
  if (resultSelection && (rowTupleLength !== undefined && resultSelection.rowHeaders?.some(tuple => tuple.length !== rowTupleLength)
    || columnTupleLength !== undefined && resultSelection.columnHeaders?.some(tuple => tuple.length !== columnTupleLength))) {
    return { ...formDataWindow(grid, { maxRows, maxColumns }), selection: { mode: 'CLIENT_EXACT_HEADERS',
      status: 'INCOMPLETE_HEADERS', applied: false, expectedHeaderLengths: {
        ...(rowTupleLength !== undefined ? { rows: rowTupleLength } : {}),
        ...(columnTupleLength !== undefined ? { columns: columnTupleLength } : {}) } } };
  }
  const columnHeaders = Array.from({ length: columnCount }, (_, index) => grid.columns.map(layer => layer[index]));
  const tupleMatches = (actual, expected) => Array.isArray(actual) && actual.length === expected.length
    && actual.every((value, index) => value === expected[index]);
  const select = (headers, requested) => {
    const indices = headers.flatMap((tuple, index) => !requested || requested.some(expected => tupleMatches(tuple, expected)) ? [index] : []);
    return { indices, ...(requested ? { matches: requested.map(tuple => ({ headers: tuple,
      indices: indices.filter(index => tupleMatches(headers[index], tuple)) })) } : {}) };
  };
  const rows = select(rowHeaders, resultSelection?.rowHeaders);
  const columns = select(columnHeaders, resultSelection?.columnHeaders);
  const rowIndices = maxRows === 0 ? rows.indices : rows.indices.slice(0, maxRows);
  const columnIndices = maxColumns === 0 ? columns.indices : columns.indices.slice(0, maxColumns);
  const takeRows = rowIndices.length, takeColumns = columnIndices.length;
  const result = { ...grid };
  if (Array.isArray(grid.columns)) result.columns = grid.columns.map(layer => Array.isArray(layer) ? columnIndices.map(index => layer[index]) : layer);
  if (Array.isArray(grid.rows)) result.rows = rowIndices.map(index => ({ ...grid.rows[index],
    ...(Array.isArray(grid.rows[index].data) ? { data: columnIndices.map(column => grid.rows[index].data[column]) } : {}) }));
  return { rowCount, columnCount, returnedRows: takeRows, returnedColumns: takeColumns,
    truncated: takeRows !== rows.indices.length || takeColumns !== columns.indices.length || !resultSelection && (takeRows !== rowCount || takeColumns !== columnCount),
    ...(resultSelection ? { selection: { mode: 'CLIENT_EXACT_HEADERS', applied: true, rowIndices, columnIndices,
      matchedRows: rows.indices.length, matchedColumns: columns.indices.length,
      ...(rows.matches ? { rowMatches: rows.matches } : {}), ...(columns.matches ? { columnMatches: columns.matches } : {}) } } : {}), grid: result };
}
