/** Whether this browser can draw a map at all (a test's DOM cannot): the stop card's and the survey card's small maps
 * (RideStopCard.tsx, SurveyCard.tsx) show their box on its own where it cannot. */
export function canDrawMap(): boolean {
  try {
    const canvas = document.createElement("canvas");
    return !!(canvas.getContext?.("webgl2") ?? canvas.getContext?.("webgl"));
  } catch {
    return false;
  }
}
