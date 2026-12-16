import { useEffect, useState } from "react";
import { api } from "../lib/api";
import type { Rates } from "../lib/types";
import { useLoad } from "../lib/useLoad";
import { Button, ErrorText, useAction } from "./ui";

/** The registry's rates: interest on what is overdue, when ground rent falls due, fees for instruments, and whether arrears stop dealings. */
export default function FeesCard({ readOnly }: { readOnly: boolean }) {
  const r = useLoad(() => api.rates());
  const [f, setF] = useState<Rates | null>(null);
  const { busy, run } = useAction();
  useEffect(() => { if (r.data) setF(r.data); }, [r.data]);
  if (r.error || !f) return r.error ? null : null;               // not in this plan: nothing to set
  const set = (part: "flat" | "pct", kind: string, v: string) => {
    const next = { ...f.fee_schedule[part] };
    if (v === "") delete next[kind]; else next[kind] = Number(v);
    setF({ ...f, fee_schedule: { ...f.fee_schedule, [part]: next } });
  };
  const save = async () => {
    const { instrument_kinds: _k, ...body } = f;
    const got = await run("rates", () => api.saveRates(body), "Rates saved");
    if (got) r.setData(got);
  };
  return (
    <form className="ge-card" onSubmit={(e) => { e.preventDefault(); void save(); }}>
      <h2>Ground rent and fees</h2>
      <ErrorText error={r.error} />
      <div className="form-grid">
        <label className="ge-field">Interest on overdue amounts (% a year)<input type="number" min={0} max={100} step="0.01" disabled={readOnly} value={f.late_penalty_pct} onChange={(e) => setF({ ...f, late_penalty_pct: Number(e.target.value) })} /></label>
        <label className="ge-field">Ground rent falls due: month<input type="number" min={1} max={12} disabled={readOnly} value={f.rent_due_month} onChange={(e) => setF({ ...f, rent_due_month: Number(e.target.value) })} /></label>
        <label className="ge-field">Due day (1 to 28)<input type="number" min={1} max={28} disabled={readOnly} value={f.rent_due_day} onChange={(e) => setF({ ...f, rent_due_day: Number(e.target.value) })} /></label>
        <label className="wide"><span><input type="checkbox" disabled={readOnly} checked={f.block_on_arrears} onChange={(e) => setF({ ...f, block_on_arrears: e.target.checked })} /> Overdue ground rent stops a transfer or mortgage being lodged or registered (otherwise it is only a warning)</span></label>
      </div>
      <h3>Fee for each instrument</h3>
      <p className="ge-small ge-muted" style={{ marginTop: 0 }}>A fixed amount, and a percentage of the consideration, added together. Leave empty for no fee.</p>
      <div className="table-wrap"><table className="ge-table"><thead><tr><th>Instrument</th><th>Fixed (₦)</th><th>% of consideration</th></tr></thead>
        <tbody>{f.instrument_kinds.map((k) => <tr key={k.kind}><td>{k.name}</td>
          <td><input type="number" min={0} step="0.01" disabled={readOnly} value={f.fee_schedule.flat[k.kind] ?? ""} onChange={(e) => set("flat", k.kind, e.target.value)} /></td>
          <td><input type="number" min={0} max={100} step="0.01" disabled={readOnly} value={f.fee_schedule.pct[k.kind] ?? ""} onChange={(e) => set("pct", k.kind, e.target.value)} /></td></tr>)}</tbody></table></div>
      {!readOnly && <div className="actions" style={{ marginTop: 12 }}><Button variant="primary" type="submit" busy={busy === "rates"}>Save rates</Button></div>}
    </form>
  );
}
