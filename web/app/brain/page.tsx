import { redirect } from "next/navigation";

/** Brain dashboard moved into Home / Simulation widgets; this route is retired. */
export default function BrainLegacyRedirect() {
  redirect("/");
}
