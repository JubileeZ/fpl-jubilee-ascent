export function table(headers, rows) {
  const header = headers.map((cell) => `<th scope="col">${cell}</th>`).join("");
  const body = rows.map((row) => {
    const { cells, cls } = Array.isArray(row) ? { cells: row } : row;
    const rowClass = cls ? ` class="${cls}"` : "";
    return `<tr${rowClass}>${cells.map((cell) => `<td>${cell}</td>`).join("")}</tr>`;
  }).join("");
  return `<div class="table-wrap" tabindex="0"><table><thead><tr>${header}</tr></thead><tbody>${body}</tbody></table></div>`;
}
