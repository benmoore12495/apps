// Kristin Family Feud — questions & config.
// KRISTIN_RANKING: for each question, the answer indexes in Kristin's order (#1 first).

const QUESTIONS = [
  { q: "Best coffee shop order?",
    choices: ["Iced latte", "Black coffee", "Cold brew", "Chai latte", "Frappuccino"] },
  { q: "Best show to binge?",
    choices: ["The Office", "Friends", "Grey's Anatomy", "Love Island", "Ted Lasso"] },
  { q: "Best dessert?",
    choices: ["Cheesecake", "Brownies", "Ice cream", "Chocolate chip cookies", "Apple pie"] },
  { q: "Best Mexican food order?",
    choices: ["Tacos", "Burrito", "Quesadilla", "Nachos", "Enchiladas"] },
  { q: "Best way to relax?",
    choices: ["Bubble bath", "Reading a book", "Netflix on the couch", "A long walk", "Shopping"] },
  { q: "Best date night?",
    choices: ["Fancy dinner", "Movie night in", "Concert", "Bowling / mini golf", "Cooking together"] },
  { q: "Worst thing on a plane?",
    choices: ["Crying baby", "Someone kicking your seat", "Middle seat", "Turbulence", "Armrest hog"] },
  { q: "Best candy?",
    choices: ["Reese's", "M&M's", "Skittles", "KitKat", "Swedish Fish"] },
  { q: "Best place to shop?",
    choices: ["Target", "Amazon", "Costco", "Trader Joe's", "TJ Maxx"] },
  { q: "Something Kristin can't live without?",
    choices: ["Iced coffee", "Chapstick", "Her phone", "Dry shampoo", "A cozy blanket"] }
];

const KRISTIN_RANKING = [
  [0, 1, 3, 2, 4], // 1  Iced latte, Black coffee, Chai latte, Cold brew, Frappuccino
  [3, 0, 2, 1, 4], // 2  Love Island, The Office, Grey's Anatomy, Friends, Ted Lasso
  [3, 4, 1, 2, 0], // 3  Choc chip cookies, Apple pie, Brownies, Ice cream, Cheesecake
  [4, 0, 1, 2, 3], // 4  Enchiladas, Tacos, Burrito, Quesadilla, Nachos
  [1, 3, 2, 0, 4], // 5  Reading, Long walk, Netflix, Bubble bath, Shopping
  [0, 1, 4, 2, 3], // 6  Fancy dinner, Movie night in, Cooking together, Concert, Bowling
  [1, 4, 2, 0, 3], // 7  Seat kicker, Armrest hog, Middle seat, Crying baby, Turbulence
  [4, 0, 2, 1, 3], // 8  Swedish Fish, Reese's, Skittles, M&M's, KitKat
  [3, 0, 1, 4, 2], // 9  Trader Joe's, Target, Amazon, TJ Maxx, Costco
  [2, 1, 0, 4, 3]  // 10 Her phone, Chapstick, Iced coffee, Cozy blanket, Dry shampoo
];

// How many answers each player picks per question.
const PICKS = 2;

// Points for picking Kristin's #1, #2, #3, #4, #5 answer.
const POINTS = [5, 4, 3, 2, 1];
const LETTERS = ["A", "B", "C", "D", "E"];
