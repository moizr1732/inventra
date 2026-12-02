
"use client";

import { useMemo, useState } from "react";
import {
  CalendarDays,
  Search,
  SlidersHorizontal,
  X,
  ArrowDownLeft,
  ArrowUpRight,
  History,
} from "lucide-react";
import type { InventoryTransaction } from "@/lib/api";

type Props = {
  transactions: InventoryTransaction[];
};

function formatNumber(value: number | string | null | undefined) {
  if (value === null || value === undefined || value === "") return "—";

  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return "—";

  return parsed.toLocaleString("en-US", {
    maximumFractionDigits: 2,
  });
}

function formatDate(value: string | null | undefined) {
  if (!value) return "—";

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;

  return date.toLocaleDateString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

function normalize(value: string | null | undefined) {
  return (value ?? "").trim().toLowerCase();
}

export default function TransactionTable({ transactions }: Props) {
  const [search, setSearch] = useState("");
  const [typeFilter, setTypeFilter] = useState("all");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");

  const transactionTypes = useMemo(
    () =>
      Array.from(
        new Set(
          transactions
            .map((transaction) => transaction.transaction_type?.trim())
            .filter((type): type is string => Boolean(type))
        )
      ).sort(),
    [transactions]
  );

  const filteredTransactions = useMemo(() => {
    const term = search.trim().toLowerCase();

    return transactions.filter((transaction) => {
      const matchesSearch =
        !term ||
        normalize(transaction.item_code).includes(term) ||
        normalize(transaction.description).includes(term) ||
        normalize(transaction.po_number).includes(term) ||
        normalize(transaction.sale_order).includes(term) ||
        normalize(transaction.transaction_type).includes(term) ||
        normalize(transaction.job).includes(term);

      const matchesType =
        typeFilter === "all" ||
        transaction.transaction_type === typeFilter;

      const transactionDate = transaction.transaction_date?.slice(0, 10) ?? "";

      const matchesStartDate =
        !startDate || (transactionDate !== "" && transactionDate >= startDate);

      const matchesEndDate =
        !endDate || (transactionDate !== "" && transactionDate <= endDate);

      return (
        matchesSearch &&
        matchesType &&
        matchesStartDate &&
        matchesEndDate
      );
    });
  }, [transactions, search, typeFilter, startDate, endDate]);

  const hasFilters =
    search.trim() !== "" ||
    typeFilter !== "all" ||
    startDate !== "" ||
    endDate !== "";

  function clearFilters() {
    setSearch("");
    setTypeFilter("all");
    setStartDate("");
    setEndDate("");
  }

  return (
    <section className="panel overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-100 px-6 py-5">
        <div>
          <h3 className="text-base font-semibold text-slate-900">
            Transaction Records
          </h3>
          <p className="mt-1 text-xs text-slate-500">
            Search and review imported historical inventory movements
          </p>
        </div>

        <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-500">
          <History size={15} />
          {filteredTransactions.length} of {transactions.length} records
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 border-b border-slate-100 bg-white px-6 py-4 md:grid-cols-2 xl:grid-cols-5">
        <div className="relative xl:col-span-2">
          <Search
            size={16}
            className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
          />
          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search item, description, PO or job..."
            aria-label="Search transactions"
            className="w-full rounded-lg border border-slate-200 bg-white py-2.5 pl-9 pr-3 text-sm text-slate-700 outline-none transition placeholder:text-slate-400 focus:border-teal-500 focus:ring-2 focus:ring-teal-100"
          />
        </div>

        <div className="relative">
          <SlidersHorizontal
            size={15}
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
          />
          <select
            value={typeFilter}
            onChange={(event) => setTypeFilter(event.target.value)}
            aria-label="Filter by transaction type"
            className="w-full appearance-none rounded-lg border border-slate-200 bg-white py-2.5 pl-9 pr-3 text-sm text-slate-700 outline-none focus:border-teal-500 focus:ring-2 focus:ring-teal-100"
          >
            <option value="all">All transaction types</option>
            {transactionTypes.map((type) => (
              <option key={type} value={type}>
                {type}
              </option>
            ))}
          </select>
        </div>

        <div className="relative">
          <CalendarDays
            size={15}
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
          />
          <input
            type="date"
            value={startDate}
            max={endDate || undefined}
            onChange={(event) => setStartDate(event.target.value)}
            aria-label="Filter transactions from date"
            className="w-full rounded-lg border border-slate-200 bg-white py-2.5 pl-9 pr-3 text-sm text-slate-700 outline-none focus:border-teal-500 focus:ring-2 focus:ring-teal-100"
          />
        </div>

        <div className="relative">
          <CalendarDays
            size={15}
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
          />
          <input
            type="date"
            value={endDate}
            min={startDate || undefined}
            onChange={(event) => setEndDate(event.target.value)}
            aria-label="Filter transactions through date"
            className="w-full rounded-lg border border-slate-200 bg-white py-2.5 pl-9 pr-3 text-sm text-slate-700 outline-none focus:border-teal-500 focus:ring-2 focus:ring-teal-100"
          />
        </div>
      </div>

      {hasFilters && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50/70 px-6 py-3">
          <p className="text-xs text-slate-500">
            Showing {filteredTransactions.length} matching{" "}
            {filteredTransactions.length === 1 ? "record" : "records"}
          </p>
          <button
            type="button"
            onClick={clearFilters}
            className="inline-flex items-center gap-1.5 text-xs font-medium text-teal-700 hover:text-teal-900"
          >
            <X size={14} />
            Clear filters
          </button>
        </div>
      )}

      {filteredTransactions.length === 0 ? (
        <div className="px-6 py-16 text-center">
          <Search className="mx-auto text-slate-300" size={34} />
          <h4 className="mt-4 font-semibold text-slate-800">
            No matching transactions
          </h4>
          <p className="mt-2 text-sm text-slate-500">
            Try another search term or adjust your filters.
          </p>
          {hasFilters && (
            <button
              type="button"
              onClick={clearFilters}
              className="mt-4 rounded-lg bg-teal-700 px-4 py-2 text-xs font-semibold text-white transition hover:bg-teal-800"
            >
              Clear filters
            </button>
          )}
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[1250px] text-left text-sm">
            <thead className="bg-slate-50 text-[11px] uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-6 py-4 font-semibold">Date</th>
                <th className="px-5 py-4 font-semibold">Transaction</th>
                <th className="px-5 py-4 font-semibold">Item</th>
                <th className="px-5 py-4 font-semibold">PO Number</th>
                <th className="px-5 py-4 text-right font-semibold">
                  Signed Quantity
                </th>
                <th className="px-5 py-4 font-semibold">UOM</th>
                <th className="px-5 py-4 text-right font-semibold">Rate</th>
                <th className="px-6 py-4 text-right font-semibold">Valuation</th>
              </tr>
            </thead>

            <tbody className="divide-y divide-slate-100">
              {filteredTransactions.map((transaction) => {
                const quantity = Number(transaction.transaction_quantity);
                const isNegative =
                  Number.isFinite(quantity) && quantity < 0;
                const isPositive =
                  Number.isFinite(quantity) && quantity > 0;

                return (
                  <tr
                    key={transaction.id}
                    className="transition hover:bg-slate-50/80"
                  >
                    <td className="whitespace-nowrap px-6 py-5 text-slate-600">
                      {formatDate(transaction.transaction_date)}
                    </td>

                    <td className="px-5 py-5">
                      <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700">
                        {!normalize(transaction.transaction_type).includes("adjustment") &&
                           (isNegative ? (
                             <ArrowUpRight size={13} />
                           ) : isPositive ? (
                             <ArrowDownLeft size={13} />
                           ) : null)}



                        {transaction.transaction_type || "Unspecified"}
                      </span>
                    </td>

                    <td className="px-5 py-5">
                      <div className="font-semibold text-slate-800">
                        {transaction.description || "Unnamed item"}
                      </div>
                      <div className="mt-1 text-xs text-slate-400">
                        {transaction.item_code || "No item code"}
                      </div>
                    </td>

                    <td className="px-5 py-5 text-slate-600">
                      {transaction.po_number || "—"}
                    </td>

                    <td
                      className={`whitespace-nowrap px-5 py-5 text-right font-semibold tabular-nums ${
                        isNegative
                          ? "text-rose-700"
                          : isPositive
                            ? "text-emerald-700"
                            : "text-slate-700"
                      }`}
                    >
                      {formatNumber(transaction.transaction_quantity)}
                    </td>

                    <td className="px-5 py-5 text-slate-600">
                      {transaction.uom || "—"}
                    </td>

                    <td className="px-5 py-5 text-right text-slate-600 tabular-nums">
                      {formatNumber(transaction.rate)}
                    </td>

                    <td className="px-6 py-5 text-right font-medium text-slate-800 tabular-nums">
                      {formatNumber(transaction.valuation)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 px-6 py-4 text-xs text-slate-400">
        <span>
          Displaying {filteredTransactions.length} of {transactions.length} loaded records
        </span>
        <span>Historical records · No current stock changes</span>
      </div>
    </section>
  );
}
