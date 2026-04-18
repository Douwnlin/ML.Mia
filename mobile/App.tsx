import { NavigationContainer, DarkTheme } from "@react-navigation/native";
import { createBottomTabNavigator } from "@react-navigation/bottom-tabs";
import { StatusBar } from "expo-status-bar";

import { BrainScreen } from "./src/screens/BrainScreen";
import { HomeScreen } from "./src/screens/HomeScreen";
import { MarketsScreen } from "./src/screens/MarketsScreen";
import { PortfolioScreen } from "./src/screens/PortfolioScreen";
import { TradeScreen } from "./src/screens/TradeScreen";


const Tab = createBottomTabNavigator();

const navTheme = {
  ...DarkTheme,
  colors: {
    ...DarkTheme.colors,
    background: "#0B0F1A",
    card: "#121826",
    primary: "#3B82F6",
    text: "#E2E8F0",
    border: "#1E293B"
  }
};

export default function App() {
  return (
    <NavigationContainer theme={navTheme}>
      <StatusBar style="light" />
      <Tab.Navigator screenOptions={{ headerShown: false }}>
        <Tab.Screen name="Home" component={HomeScreen} />
        <Tab.Screen name="Markets" component={MarketsScreen} />
        <Tab.Screen name="Trade" component={TradeScreen} />
        <Tab.Screen name="Portfolio" component={PortfolioScreen} />
        <Tab.Screen name="Brain" component={BrainScreen} />
      </Tab.Navigator>
    </NavigationContainer>
  );
}
