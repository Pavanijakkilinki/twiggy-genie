export interface CuisineVisual {
  gradient: string;
  accent: string;
  emoji: string;
  tagline: string;
}

const CUISINE_THEMES: Record<string, CuisineVisual> = {
  "south indian": {
    gradient: "from-amber-400 via-orange-400 to-rose-400",
    accent: "bg-amber-100 text-amber-800",
    emoji: "🥞",
    tagline: "Crispy dosas & aromatic sambar",
  },
  "north indian": {
    gradient: "from-orange-500 via-red-500 to-amber-500",
    accent: "bg-orange-100 text-orange-800",
    emoji: "🍛",
    tagline: "Rich gravies & warm tandoor breads",
  },
  biryani: {
    gradient: "from-amber-500 via-orange-600 to-yellow-600",
    accent: "bg-yellow-100 text-yellow-800",
    emoji: "🍚",
    tagline: "Slow-cooked saffron rice feasts",
  },
  chinese: {
    gradient: "from-rose-500 via-red-500 to-orange-500",
    accent: "bg-rose-100 text-rose-800",
    emoji: "🍜",
    tagline: "Wok-tossed noodles & bold sauces",
  },
  desserts: {
    gradient: "from-pink-400 via-fuchsia-400 to-rose-400",
    accent: "bg-pink-100 text-pink-800",
    emoji: "🍨",
    tagline: "Sweet indulgence & chilled treats",
  },
  healthy: {
    gradient: "from-emerald-400 via-teal-500 to-green-500",
    accent: "bg-emerald-100 text-emerald-800",
    emoji: "🥗",
    tagline: "Fresh bowls & clean flavors",
  },
  seafood: {
    gradient: "from-sky-400 via-cyan-500 to-blue-500",
    accent: "bg-sky-100 text-sky-800",
    emoji: "🦐",
    tagline: "Coastal spices & ocean catches",
  },
  "street food": {
    gradient: "from-purple-500 via-pink-500 to-orange-400",
    accent: "bg-purple-100 text-purple-800",
    emoji: "🌮",
    tagline: "Tangy chaats & crispy bites",
  },
};

export function getCuisineTheme(cuisine: string): CuisineVisual {
  const key = cuisine.toLowerCase();
  for (const [k, visual] of Object.entries(CUISINE_THEMES)) {
    if (key.includes(k)) return visual;
  }
  return {
    gradient: "from-orange-400 via-amber-400 to-rose-400",
    accent: "bg-orange-100 text-orange-800",
    emoji: "🍽️",
    tagline: "Freshly crafted local dishes",
  };
}

export function formatINR(amount: number): string {
  return `₹${amount.toLocaleString("en-IN", { minimumFractionDigits: amount % 1 === 0 ? 0 : 2, maximumFractionDigits: 2 })}`;
}

export const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
export const CUISINES = [
  "South Indian",
  "North Indian",
  "Biryani",
  "Chinese",
  "Desserts",
  "Healthy",
  "Seafood",
  "Street Food",
];
export const COMMON_ALLERGENS = ["peanut", "tree_nut", "dairy", "gluten", "soy", "egg"];
export const PRICE_BAND_LABELS: Record<string, string> = {
  "1": "₹ Budget",
  "2": "₹₹ Moderate",
  "3": "₹₹₹ Premium",
};
