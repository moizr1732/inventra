
import {
  ArrowDownLeft,
  ArrowUpRight,
  History,
  Package,
  ReceiptText,
} from "lucide-react";
import { AppShell, InlineNotice } from "@/components/AppShell";
import { inventraApi, type InventoryTransaction } from "@/lib/api";
import TransactionTable from "./TransactionTable";

import { redirect } from "next/navigation";
import { hasValidSession } from "@/lib/auth";

export const dynamic = "force-dynamic";

function formatNumber(value: number | string | null | undefined) {
  if (value === null || value === undefined || value === "") return "—";

  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return "—";

  return parsed.toLocaleString("en-US", {
    maximumFractionDigits: 2,
  });
}

function formatCurrency(value: number | string | null | undefined) {
  if (value === null || value === undefined || value === "") return "—";

  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return "—";

  return parsed.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function StatCard({
  title,
  value,
  description,
  icon: Icon,
}: {
  title: string;
  value: string;
  description: string;
  icon: typeof History;
}) {
  return (
    <div className="metric-card">
      <div className="flex items-start justify-between">
        <div>
          <p className="text-sm font-medium text-slate-500">{title}</p>
          <h2 className="mt-3 text-2xl font-semibold tracking-tight text-slate-900">
            {value}
          </h2>
          <p className="mt-2 text-xs text-slate-500">{description}</p>
        </div>
        <div className="metric-icon">
          <Icon size={20} />
        </div>
      </div>
    </div>
  );
}

async function getTransactions(): Promise<{
  transactions: InventoryTransaction[];
  error: string | null;
}> {
  try {
    const transactions = await inventraApi.getTransactions({
      skip: 0,
      limit: 500,
    });

    return {
      transactions: Array.isArray(transactions) ? transactions : [],
      error: null,
    };
  } catch (error) {
    console.error("Failed to load transaction history:", error);

    return {
      transactions: [],
      error:
        error instanceof Error
          ? error.message
          : "Unable to load transaction history.",
    };
  }
}

export default async function TransactionHistoryPage() {
  if (!(await hasValidSession())) {
    redirect("/login");
  }

  const { transactions, error } = await getTransactions();

  const transactionCount = transactions.length;
  const issueCount = transactions.filter((transaction) =>
    (transaction.transaction_type ?? "").toLowerCase().includes("issue")
  ).length;

  const receiptCount = transactions.filter((transaction) =>
  (transaction.transaction_type ?? "").toLowerCase().includes("receipt")
).length;

  const adjustmentCount = transactions.filter((transaction) =>
  (transaction.transaction_type ?? "").toLowerCase().includes("adjustment")
).length;

  // Valuation is meaningful as a signed total only within this imported dataset.
  const totalValuation = transactions.reduce(
    (total, transaction) => total + Number(transaction.valuation ?? 0),
    0
  );

  return (
    <AppShell>
      <main id="main-content" className="min-w-0 flex-1 overflow-x-hidden">
        <header className="flex h-[76px] items-center justify-between border-b border-slate-200 bg-white px-8">
          <div>
            <p className="text-xs text-slate-400">
              Workspace / <span className="text-slate-700">Transaction History</span>
            </p>
            <h2 className="mt-1 text-lg font-semibold text-slate-900">
              Transaction History
            </h2>
          </div>

          <div className="flex items-center gap-3">
            <span className="rounded-full border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-medium text-amber-700">
              Synthetic demo data
            </span>
            <div className="flex h-9 w-9 items-center justify-center rounded-full bg-[#173A59] text-sm font-semibold text-white">
              A
            </div>
          </div>
        </header>

        <div className="mx-auto max-w-[1500px] space-y-7 p-8">
          <section className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
                Historical Inventory Movements
              </h1>
              <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-500">
                Review imported historical receipts, issues and stock adjustments.
                These records are separate from current inventory balances and do
                not change on-hand stock or demand forecasts.
              </p>
            </div>

            <div className="text-xs text-slate-400">
              Imported sample records · Maximum 500 displayed
            </div>
          </section>

          {error && (
            <InlineNotice>
              <p className="font-semibold">Transaction history unavailable</p>
              <p className="mt-1">{error}</p>
            </InlineNotice>
          )}

          <section className="grid grid-cols-1 gap-5 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-5">
            <StatCard
              title="Transactions"
              value={formatNumber(transactionCount)}
              description="Imported historical records"
              icon={History}
            />
            <StatCard
              title="Issue Records"
              value={formatNumber(issueCount)}
              description="Historical issue transactions"
              icon={ArrowUpRight}
            />
            <StatCard
              title="Receipt Records"
              value={formatNumber(receiptCount)}
              description="Historical receipt transactions"
              icon={ArrowDownLeft}
            />

            <StatCard
              title="Adjustment Records"
              value={formatNumber(adjustmentCount)}
              description="Historical inventory adjustments"
              icon={History}
            />
            <StatCard
              title="Net Valuation"
              value={formatCurrency(totalValuation)}
              description="Signed valuation · Imported dataset"
              icon={ReceiptText}
            />
          </section>

          <TransactionTable transactions={transactions} />

          <section className="panel flex items-start gap-3 p-5">
            <div className="metric-icon shrink-0">
              <Package size={19} />
            </div>
            <div>
              <h3 className="font-semibold text-slate-900">
                Historical data integrity
              </h3>
              <p className="mt-1 text-sm leading-6 text-slate-500">
                Transaction quantities retain their original signs and units of
                measure. Quantities across different units are never combined.
                Historical transactions are not current stock balances.
              </p>
            </div>
          </section>

          <p className="text-center text-[11px] text-slate-400">
            Inventra · Inventory Intelligence · Synthetic demonstration data
          </p>
        </div>
      </main>
    </AppShell>
  );
}
