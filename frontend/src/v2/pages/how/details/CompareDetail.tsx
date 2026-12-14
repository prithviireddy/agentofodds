// "Comparison with other systems": the owner-approved comparison table, with our column highlighted.
import type { DetailProps } from "../deck/contract";

interface Mark {
  glyph: string;
  colour: string;
}

const MARKS: Record<string, Mark> = {
  Yes: { glyph: "✓", colour: "var(--dk-buy)" },
  No: { glyph: "✕", colour: "var(--dk-avoid)" },
  Partly: { glyph: "◐", colour: "var(--dk-muted)" },
  Partial: { glyph: "◐", colour: "var(--dk-muted)" },
  Limited: { glyph: "◐", colour: "var(--dk-muted)" },
};

const COLUMNS = ["FinAgent", "HARLF", "MAMA", "Agent of Odds"];

const ROWS: { feature: string; cells: string[] }[] = [
  {
    feature: "Reads financial documents",
    cells: ["Limited", "Limited", "No", "Yes"],
  },
  {
    feature: "Checks risk",
    cells: ["Trading metrics only", "Yes", "Yes", "Yes"],
  },
  {
    feature: "Fits the investor",
    cells: ["No", "Limited", "No", "Partly: risk level"],
  },
  {
    feature: "Shows its evidence",
    cells: ["Reasoning only", "Limited", "No", "Yes"],
  },
  {
    feature: "Research and portfolio in one",
    cells: ["No", "Partial", "Partial", "Yes"],
  },
];

const OUR_COLUMN = COLUMNS.length - 1;

function Cell({ text, ours }: { text: string; ours: boolean }) {
  const mark = MARKS[text.split(":")[0] ?? ""];
  return (
    <td className={ours ? "dd-our" : undefined}>
      {mark && (
        <>
          <span style={{ color: ours ? "var(--dk-on)" : mark.colour }}>
            {mark.glyph}
          </span>{" "}
        </>
      )}
      {text}
    </td>
  );
}

export function CompareDetail(_props: DetailProps) {
  return (
    <div className="dd-screen">
      <h1 className="dd-title">Compared with other systems</h1>
      <table className="dd-table">
        <thead>
          <tr>
            <th className="dd-table-feature" scope="col">
              <span className="dd-visually-hidden">Feature</span>
            </th>
            {COLUMNS.map((column, index) => (
              <th
                key={column}
                scope="col"
                className={
                  index === OUR_COLUMN ? "dd-our dd-table-ours" : undefined
                }
              >
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {ROWS.map((row) => (
            <tr key={row.feature}>
              <th scope="row">{row.feature}</th>
              {row.cells.map((cell, index) => (
                <Cell key={index} text={cell} ours={index === OUR_COLUMN} />
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
