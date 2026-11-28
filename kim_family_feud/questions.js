// Kim Family Feud — questions & config.
// KIM_RANKING: for each question, the answer indexes in Kim's order (#1 first).

const QUESTIONS = [
  { q: "Best brunch order?",
    choices: ["Eggs Benedict", "Avocado toast", "French toast", "Omelet", "Chicken & waffles"] },
  { q: "Best game night game?",
    choices: ["Monopoly", "Uno", "Scrabble", "Cards Against Humanity", "Catan"] },
  { q: "Best kind of music?",
    choices: ["Country", "Pop", "Classic rock", "Hip-hop", "90s & 2000s throwbacks"] },
  { q: "Best salty snack?",
    choices: ["Popcorn", "Pretzels", "Potato chips", "Cheez-Its", "Goldfish"] },
  { q: "Best vacation spot?",
    choices: ["Hawaii", "Paris", "Disney World", "New York City", "Cancún"] },
  { q: "Best kind of weather?",
    choices: ["Sunny and 75", "Snowy day", "Rainy day", "Crisp fall day", "Hot summer day"] },
  { q: "Most annoying thing?",
    choices: ["Slow walkers", "Loud chewers", "People running late", "Reply-all emails", "Bad drivers"] },
  { q: "Best pasta dish?",
    choices: ["Spaghetti & meatballs", "Fettuccine Alfredo", "Lasagna", "Mac & cheese", "Penne alla vodka"] },
  { q: "Best Disney movie?",
    choices: ["The Lion King", "Frozen", "Moana", "Toy Story", "Beauty and the Beast"] },
  { q: "Kim's dream job?",
    choices: ["Talk show host", "Bakery owner", "Travel blogger", "Dog walker", "Interior designer"] }
];

const KIM_RANKING = [null, null, null, null, null, null, null, null, null, null];

// How many answers each player picks per question.
const PICKS = 2;

// Points for picking Kim's #1, #2, #3, #4, #5 answer.
const POINTS = [5, 4, 3, 2, 1];
const LETTERS = ["A", "B", "C", "D", "E"];
