import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Button } from "../ui";
import type { Company } from "../types";
import "../styles/newrun.css";

const ALL_SECTORS = "__all__";

export interface CompanyPickerProps {
  companies: Company[];
  selected: string[];
  onChange: (symbols: string[]) => void;
}

interface SectorCheckboxProps {
  sector: string;
  count: number;
  total: number;
  state: SectorState;
  onToggle: () => void;
}

type SectorState = "none" | "some" | "all";

/** Plain-text search over symbol, name and sector, case-insensitive. */
function matches(company: Company, needle: string): boolean {
  return [company.symbol, company.name, company.sector].some((text) =>
    String(text ?? "")
      .toLowerCase()
      .includes(needle),
  );
}

/** Sector checkbox. Checked when every company in the sector is selected, indeterminate when some are. */
function SectorCheckbox({
  sector,
  count,
  total,
  state,
  onToggle,
}: SectorCheckboxProps) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = state === "some";
  }, [state]);
  return (
    <label className="picker-sector-head">
      <input
        ref={ref}
        type="checkbox"
        checked={state === "all"}
        onChange={onToggle}
      />
      <span>
        {sector}{" "}
        <span className="picker-count">
          ({count} of {total})
        </span>
      </span>
    </label>
  );
}

/**
 * Company selection: search, sector chips, sector-grouped checkboxes.
 * Filters only change what is visible; the selection is always the full list.
 */
export default function CompanyPicker({
  companies,
  selected,
  onChange,
}: CompanyPickerProps) {
  const [query, setQuery] = useState("");
  const [activeSector, setActiveSector] = useState(ALL_SECTORS);
  const searchId = useId();

  const chosen = useMemo(() => new Set(selected), [selected]);

  // Every sector, with all its companies, in alphabetical order.
  const bySector = useMemo(() => {
    const groups = new Map<string, Company[]>();
    for (const company of companies) {
      const sector = company.sector || "Other";
      let members = groups.get(sector);
      if (!members) {
        members = [];
        groups.set(sector, members);
      }
      members.push(company);
    }
    return groups;
  }, [companies]);
  const sectors = useMemo(
    () => [...bySector.keys()].sort((a, b) => a.localeCompare(b)),
    [bySector],
  );

  const needle = query.trim().toLowerCase();
  const visibleGroups = sectors
    .filter((sector) => activeSector === ALL_SECTORS || activeSector === sector)
    .map((sector) => ({
      sector,
      members: (bySector.get(sector) ?? []).filter(
        (company) => !needle || matches(company, needle),
      ),
    }))
    .filter((group) => group.members.length > 0);

  const selectedCount = companies.filter((company) =>
    chosen.has(company.symbol),
  ).length;
  const total = companies.length;

  const sectorState = (members: Company[]): SectorState => {
    const count = members.filter((company) =>
      chosen.has(company.symbol),
    ).length;
    if (count === 0) return "none";
    return count === members.length ? "all" : "some";
  };

  const toggleSector = (members: Company[], state: SectorState) => {
    const symbols = members.map((company) => company.symbol);
    if (state === "all") {
      const drop = new Set(symbols);
      onChange(selected.filter((symbol) => !drop.has(symbol)));
    } else {
      onChange([
        ...selected,
        ...symbols.filter((symbol) => !chosen.has(symbol)),
      ]);
    }
  };

  const toggleCompany = (symbol: string) => {
    onChange(
      chosen.has(symbol)
        ? selected.filter((item) => item !== symbol)
        : [...selected, symbol],
    );
  };

  return (
    <div className="picker">
      <div className="picker-search">
        <label className="picker-label" htmlFor={searchId}>
          Find companies
        </label>
        <input
          id={searchId}
          className="picker-input"
          type="search"
          value={query}
          placeholder="Symbol, name or sector"
          autoComplete="off"
          onChange={(event) => setQuery(event.target.value)}
          // Enter in this field must not submit the enclosing run form.
          onKeyDown={(event) => {
            if (event.key === "Enter") event.preventDefault();
          }}
        />
      </div>

      <div className="picker-chips" role="group" aria-label="Filter by sector">
        <button
          type="button"
          className="picker-chip"
          aria-pressed={activeSector === ALL_SECTORS}
          onClick={() => setActiveSector(ALL_SECTORS)}
        >
          All sectors
        </button>
        {sectors.map((sector) => (
          <button
            key={sector}
            type="button"
            className="picker-chip"
            aria-pressed={activeSector === sector}
            onClick={() => setActiveSector(sector)}
          >
            {sector}
          </button>
        ))}
      </div>

      <div className="picker-actions">
        <Button
          kind="secondary"
          onClick={() => onChange(companies.map((c) => c.symbol))}
        >
          Select all
        </Button>
        <Button kind="secondary" onClick={() => onChange([])}>
          Clear
        </Button>
      </div>

      <p className="picker-count-line" aria-live="polite">
        {selectedCount} of {total} companies selected
        {selectedCount < 2 ? ". Choose at least 2 companies." : null}
      </p>

      {visibleGroups.length === 0 ? (
        <p className="picker-empty">No companies match this search.</p>
      ) : (
        <ul className="picker-sectors">
          {visibleGroups.map(({ sector, members }) => {
            const all = bySector.get(sector) ?? [];
            const state = sectorState(all);
            const count = all.filter((company) =>
              chosen.has(company.symbol),
            ).length;
            return (
              <li key={sector} className="picker-sector">
                <SectorCheckbox
                  sector={sector}
                  count={count}
                  total={all.length}
                  state={state}
                  onToggle={() => toggleSector(all, state)}
                />
                <ul className="picker-companies">
                  {members.map((company) => (
                    <li key={company.symbol}>
                      <label className="picker-company">
                        <input
                          type="checkbox"
                          checked={chosen.has(company.symbol)}
                          onChange={() => toggleCompany(company.symbol)}
                        />
                        <span className="picker-company-text">
                          <span className="picker-symbol">
                            {company.symbol}
                          </span>
                          <span className="picker-name">{company.name}</span>
                          <span className="picker-sector-tag">{sector}</span>
                        </span>
                      </label>
                    </li>
                  ))}
                </ul>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
