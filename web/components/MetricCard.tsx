"use client";

import { motion } from "framer-motion";

type Props = {
  title: string;
  value: string;
  colorClass?: string;
  subtitle?: string;
};

export default function MetricCard({ title, value, colorClass = "text-white", subtitle }: Props) {
  return (
    <motion.div
      whileHover={{ scale: 1.03 }}
      className="rounded-2xl border border-gray-800 bg-gradient-to-br from-[#121826] to-[#0B0F1A] p-4 shadow-lg"
    >
      <p className="text-gray-400">{title}</p>
      <h2 className={`text-xl font-bold ${colorClass}`}>{value}</h2>
      {subtitle ? <p className="mt-1 text-xs text-gray-500">{subtitle}</p> : null}
    </motion.div>
  );
}
