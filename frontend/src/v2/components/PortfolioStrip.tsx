import {
  ARROW,
  direction,
  money,
  percent,
  shortDate,
  signedPercent,
} from "../format";
import { Button, Notice } from "../ui";
import type { LoadStatus } from "../appTypes";
import type { PortfolioResponse } from "../types";
import "../styles/home.css";

export interface PortfolioStripProps {
  portfolio: PortfolioResponse | null;
  status: LoadStatus;
  navigate?: (path: string) => void;
}

// The top strip of the home page: the practice portfolio's value, its gain since purchase and the expected swing.
// Every figure is from the API; a null total shows a dash.
export default function PortfolioStrip({
  portfolio,
  status,
  navigate,
}: PortfolioStripProps) {
  if (status === "loading") {
    return (
      <section className="strip strip-state">
        <p role="status">Loading your portfolio…</p>
      </section>
    );
  }

  if (status === "error") {
    return (
      <section className="strip strip-state">
        <Notice tone="error">
          Your portfolio could not be loaded. Reload the page to try again. If
          this keeps happening, check that the server is running.
        </Notice>
      </section>
    );
  }

  if (status === "none" || !portfolio) {
    return (
      <section className="strip strip-empty">
        <div className="strip-empty-text">
          <h2 className="strip-empty-title">No approved portfolio yet.</h2>
          <p className="strip-empty-body">
            Run the agents to research companies and build one. Nothing is
            bought for real.
          </p>
        </div>
        <Button kind="primary" href="/new">
          New research run
        </Button>
      </section>
    );
  }

  const dir = direction(portfolio.gain);
  const href = `/agents/${portfolio.run_id}`;

  return (
    <section className="strip" aria-label="Your practice portfolio">
      <div className="strip-cell">
        <span className="strip-label">Portfolio value</span>
        <span className="strip-value">{money(portfolio.value)}</span>
      </div>
      <div className="strip-cell">
        <span className="strip-label">
          Since you bought, {shortDate(portfolio.opened_at)}
        </span>
        <span className={`strip-gain is-${dir}`}>
          <span aria-hidden="true">{ARROW[dir]}</span>{" "}
          <span>{money(Math.abs(Number(portfolio.gain)))}</span>{" "}
          <span>({signedPercent(portfolio.gain_pct)})</span>
        </span>
      </div>
      <div className="strip-cell">
        <span className="strip-label">Expected yearly swing</span>
        <span className="strip-swing">
          {percent(portfolio.expected_volatility, 1)}
        </span>
      </div>
      <div className="strip-action">
        <Button
          kind="secondary"
          href={href}
          onClick={(event) => {
            event.preventDefault();
            navigate?.(href);
          }}
        >
          See how the agents decided
        </Button>
      </div>
    </section>
  );
}
