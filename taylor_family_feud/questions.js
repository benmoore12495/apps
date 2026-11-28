// Taylor Family Feud — questions & config.
// TAYLOR_RANKING: for each question, the answer indexes in Taylor's order (#1 first).

const QUESTIONS = [
  { q: "Best sandwich?",
    choices: ["Grilled cheese", "BLT", "Turkey club", "Philly cheesesteak", "PB&J"] },
  { q: "Best cereal?",
    choices: ["Cinnamon Toast Crunch", "Honey Bunches of Oats", "Frosted Mini-Wheats", "Honey Nut Cheerios", "Cocoa Puffs"] },
  { q: "Best streaming service?",
    choices: ["Netflix", "Hulu", "Disney+", "HBO Max", "YouTube"] },
  { q: "Best outdoor activity?",
    choices: ["Hiking", "Kayaking", "Boating", "Skiing", "Going to the beach"] },
  { q: "Best kind of restaurant?",
    choices: ["Sushi", "Italian", "Steakhouse", "Thai", "Mexican"] },
  { q: "Best day of the week?",
    choices: ["Friday", "Saturday", "Sunday", "Thursday", "Wednesday"] },
  { q: "Worst smell?",
    choices: ["Wet dog", "Bad breath", "Garbage", "Old leftovers", "Body odor"] },
  { q: "Best fruit?",
    choices: ["Strawberries", "Watermelon", "Mango", "Grapes", "Pineapple"] },
  { q: "Best pizza style?",
    choices: ["New York thin crust", "Chicago deep dish", "Detroit-style", "Neapolitan / wood-fired", "Stuffed crust"] },
  { q: "Taylor's spirit animal?",
    choices: ["Golden retriever", "Sloth", "Dolphin", "Cat", "Owl"] }
];

const TAYLOR_RANKING = [
  [1, 0, 2, 3, 4], // 1  BLT, Grilled cheese, Turkey club, Philly cheesesteak, PB&J
  [1, 2, 3, 4, 0], // 2  Honey Bunches of Oats, Frosted Mini-Wheats, Honey Nut Cheerios, Cocoa Puffs, Cinnamon Toast Crunch
  [0, 1, 3, 2, 4], // 3  Netflix, Hulu, HBO Max, Disney+, YouTube
  [4, 3, 2, 0, 1], // 4  Beach, Skiing, Boating, Hiking, Kayaking
  [1, 4, 0, 3, 2], // 5  Italian, Mexican, Sushi, Thai, Steakhouse
  [1, 0, 2, 3, 4], // 6  Saturday, Friday, Sunday, Thursday, Wednesday
  [2, 1, 3, 4, 0], // 7  Garbage, Bad breath, Old leftovers, Body odor, Wet dog
  [0, 3, 4, 2, 1], // 8  Strawberries, Grapes, Pineapple, Mango, Watermelon
  [0, 1, 2, 4, 3], // 9  NY thin crust, Chicago deep dish, Detroit, Stuffed crust, Neapolitan
  [3, 4, 0, 1, 2]  // 10 Cat, Owl, Golden retriever, Sloth, Dolphin
];

// How many answers each player picks per question.
const PICKS = 2;

// Points for picking Taylor's #1, #2, #3, #4, #5 answer.
const POINTS = [5, 4, 3, 2, 1];
const LETTERS = ["A", "B", "C", "D", "E"];
