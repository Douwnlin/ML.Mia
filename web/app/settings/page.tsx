import TelegramSettings from "@/components/TelegramSettings";
import WidgetShell from "@/components/WidgetShell";

export default function SettingsPage() {
  return (
    <div className="pointer-events-none w-full max-w-6xl space-y-6">
      <div className="pointer-events-auto">
        <TelegramSettings />
      </div>
      <div className="pointer-events-auto min-h-0 w-full">
        <WidgetShell storageKey="mia-settings" />
      </div>
    </div>
  );
}
