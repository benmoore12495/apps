// Ben Family Feud — questions & config.
// BEN_RANKING: for each question, the answer indexes in Ben's order (#1 first).
// Leave a question as null until Ben ranks it; the host page can also set
// rankings live (stored in Firebase, which overrides these defaults).

const QUESTIONS = [
  { q: "Best Thanksgiving side dish?",
    choices: ["Mashed potatoes", "Stuffing", "Mac & cheese", "Green bean casserole", "Cranberry sauce"] },
  { q: "Best golf tournament to watch?",
    choices: ["The Masters", "U.S. Open", "The Open Championship", "PGA Championship", "Ryder Cup"] },
  { q: "Best pizza topping?",
    choices: ["Pepperoni", "Sausage", "Mushrooms", "Buffalo chicken", "Pineapple"] },
  { q: "Best fast food spot?",
    choices: ["Chick-fil-A", "McDonald's", "Chipotle", "Taco Bell", "Wendy's"] },
  { q: "Best kind of vacation?",
    choices: ["Beach", "Mountains / skiing", "Big city", "Golf trip", "Cruise"] },
  { q: "Best breakfast food?",
    choices: ["Bacon & eggs", "Pancakes", "Breakfast burrito", "Bagel", "Waffles"] },
  { q: "Worst household chore?",
    choices: ["Dishes", "Laundry", "Mowing the lawn", "Cleaning the bathroom", "Taking out the trash"] },
  { q: "Best holiday?",
    choices: ["Christmas", "Thanksgiving", "Fourth of July", "Halloween", "New Year's Eve"] },
  { q: "Best ice cream flavor?",
    choices: ["Cookie dough", "Mint chocolate chip", "Cookies & cream", "Chocolate", "Vanilla"] },
  { q: "Something Ben can't live without?",
    choices: ["Phone", "Coffee", "Golf clubs", "Sports on TV", "A good nap"] }
];

const BEN_RANKING = [null, null, null, null, null, null, null, null, null, null];

// Points for picking Ben's #1, #2, #3, #4, #5 answer.
const POINTS = [5, 4, 3, 2, 1];
const LETTERS = ["A", "B", "C", "D", "E"];
const HOST_PASSWORD = "ben";
const DB_ROOT = "ben_feud";
