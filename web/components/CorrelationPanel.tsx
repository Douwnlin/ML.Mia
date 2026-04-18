"use client";

type CorrSnapshot = {
  symbols: string[];
  values: Record<string, Record<string, number>>;
};

export default function CorrelationPanel({
  snapshot,
  warning,
}: {
  snapshot?: CorrSnapshot;
  warning?: string;
}) {
  const symbols = snapshot?.symbols ?? [];
  return (
    <div className="rounded-xl border border-gray-800 bg-[#121826] p-4">
      <h2 className="mb-3 font-semibold">Correlation Matrix</h2>
      {warning ? <p className="mb-2 text-sm text-yellow-400">⚠ {warning}</p> : null}
      {symbols.length ? (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-gray-400">
                <th className="py-1 text-left">Asset</th>
                {symbols.map((s) => (
                  <th key={s} className="py-1 text-right">
                    {s}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {symbols.map((row) => (
                <tr key={row} className="border-t border-gray-700">
                  <td className="py-1 text-gray-200">{row}</td>
                  {symbols.map((col) => (
                    <td key={`${row}-${col}`} className="py-1 text-right text-gray-300">
                      {(snapshot?.values?.[row]?.[col] ?? 0).toFixed(2)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="text-sm text-gray-400">No correlation data yet.</p>
      )}
    </div>
  );
}
