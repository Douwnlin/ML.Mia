import type { Route } from "next";

export const NAVIGATION_ROUTES = ["/", "/simulation", "/strategy", "/settings"] as const satisfies ReadonlyArray<Route>;

export const resolveRouteIndex = (pathname: string) =>
  NAVIGATION_ROUTES.findIndex((route) => pathname === route || pathname.startsWith(`${route}/`));
