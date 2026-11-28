// Taylor Family Feud — questions & config.
// TAYLOR_RANKING: for each question, the answer indexes in Taylor's order (#1 first).

const QUESTIONS = [
  { q: "Best sandwich?",
    choices: ["Grilled cheese", "BLT", "Turkey club", "Philly cheesesteak", "PB&J"] },
  { q: "Best cereal?",
    choices: ["Cinnamon Toast Crunch", "Lucky Charms", "Frosted Flakes", "Honey Nut Cheerios", "Fruity Pebbles"] },
  { q: "Best streaming service?",
    choices: ["Netflix", "Hulu", "Disney+", "HBO Max", "YouTube"] },
  { q: "Best outdoor activity?",
    choices: ["Hiking", "Kayaking", "Biking", "Camping", "Going to the beach"] },
  { q: "Best kind of restaurant?",
    choices: ["Sushi", "Italian", "Steakhouse", "Thai", "Burger joint"] },
  { q: "Best day of the week?",
    choices: ["Friday", "Saturday", "Sunday", "Thursday", "Wednesday"] },
  { q: "Worst smell?",
    choices: ["Wet dog", "Burnt popcorn", "Garbage", "Gas station", "Stinky feet"] },
  { q: "Best fruit?",
    choices: ["Strawberries", "Watermelon", "Mango", "Grapes", "Pineapple"] },
  { q: "Best decade for music?",
    choices: ["60s", "70s", "80s", "90s", "2000s"] },
  { q: "Taylor's spirit animal?",
    choices: ["Golden retriever", "Sloth", "Dolphin", "Cat", "Owl"] }
];

const TAYLOR_RANKING = [null, null, null, null, null, null, null, null, null, null];

// How many answers each player picks per question.
const PICKS = 2;

// Points for picking Taylor's #1, #2, #3, #4, #5 answer.
const POINTS = [5, 4, 3, 2, 1];
const LETTERS = ["A", "B", "C", "D", "E"];
