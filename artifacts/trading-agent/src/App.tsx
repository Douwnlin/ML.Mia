import { Switch, Route, Router as WouterRouter } from "wouter";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Toaster } from "@/components/ui/toaster";
import { TooltipProvider } from "@/components/ui/tooltip";
import { CurrencyProvider } from "@/contexts/currency-context";
import { AgentRunnerProvider } from "@/contexts/agent-runner-context";
import NotFound from "@/pages/not-found";

import { MainLayout } from "@/components/layout/main-layout";
import Dashboard from "@/pages/dashboard";
import Simulator from "@/pages/simulator";
import ChartView from "@/pages/chart";
import Portfolio from "@/pages/portfolio";
import Config from "@/pages/config";
import Learning from "@/pages/learning";
import Rotation from "@/pages/rotation";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 0,
      refetchOnWindowFocus: true,
      refetchOnReconnect: true,
    },
  },
});

function Router() {
  return (
    <MainLayout>
      <Switch>
        <Route path="/" component={Dashboard} />
        <Route path="/simulator" component={Simulator} />
        <Route path="/chart/:symbol" component={ChartView} />
        <Route path="/portfolio" component={Portfolio} />
        <Route path="/config" component={Config} />
        <Route path="/learning" component={Learning} />
        <Route path="/rotation" component={Rotation} />
        <Route component={NotFound} />
      </Switch>
    </MainLayout>
  );
}

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <CurrencyProvider>
        <TooltipProvider>
          <AgentRunnerProvider>
            <WouterRouter base={import.meta.env.BASE_URL.replace(/\/$/, "")}>
              <Router />
            </WouterRouter>
            <Toaster />
          </AgentRunnerProvider>
        </TooltipProvider>
      </CurrencyProvider>
    </QueryClientProvider>
  );
}

export default App;
