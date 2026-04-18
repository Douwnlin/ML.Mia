import { redirect } from "next/navigation";

/** @deprecated Use `/simulation` — paper trading dashboard. */
export default function SimLegacyRedirect() {
  redirect("/simulation");
}
