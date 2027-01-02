import { createContext } from "react";
import type { TripSpeed } from "../lib/ridingSpeed.ts";

/** The speed in use on the ride type in use, for the ride type graphs: kept or not, they show what the plan is made with. */
export const TripSpeedInUse = createContext<TripSpeed | null>(null);
