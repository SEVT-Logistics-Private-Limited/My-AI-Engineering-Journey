"""Reference rule planner for Plan Spec v3. plan(request) -> (http_status, body). No dependencies except jsonschema.

It is the executable meaning of PLAN_SPEC_V3.md section 4. The robot side uses it as the fallback planner; the planner
side may use it as the starting point of its own service.

How a sentence is read:
  normalise    one plain way to say the same: typing mistakes, manners, "look for" -> "find", "out of" -> "from"
  places       every place becomes a preposition and one word: "from the shelf near the door in the kitchen" -> "from # near # in @KITCHEN@"
  find_object  which block, and which verb asks for it
  follow       from left to right: where the block is, and where it is to go
  read         the table of section 4.4, row by row; a word that is left over is never skipped: the sentence is refused
"""
import json
import re
import unicodedata
from pathlib import Path

from jsonschema import Draft202012Validator

HERE = Path(__file__).parent
REQUEST = Draft202012Validator(json.loads((HERE / "request_schema_v3.json").read_text()))
VERSION, CONFIDENCE = "3", 0.95
OBJECTS = ["RED_BLOCK", "BLUE_BLOCK", "GREEN_BLOCK", "ANY_BLOCK"]
ROOMS = ["KITCHEN", "BEDROOM_1", "BEDROOM_2"]

# Words, as in section 4. Text is compared after ``normalise``.
COLOURS = ("red", "blue", "green")
OTHER_COLOURS = set("yellow orange purple violet pink white black brown grey gray gold golden silver crimson scarlet maroon navy cyan teal "
                    "turquoise beige magenta lilac".split())
OTHER_THINGS = (r"ball|cup|mug|bottle|glass|plate|bowl|spoon|fork|knife|book|phone|remote|toy|key|keys|pen|bag|shoe|shoes|"
                r"towel|box|chair|table lamp|lamp|laptop|tea|coffee|water|food|charger|photo|picture|(?:the|a|my) can")
NUMBERS = "zero two three four five six seven eight nine ten"
UNKNOWN_ROOMS = (r"bath ?rooms?|toilet(?! (?:paper|brush|roll|seat|tank|lid|bowl)\b)|wash ?room|rest ?room|balcony|utility(?: room)?|garage|store ?room|"
                 r"passage|corridor|hallway|terrace|garden|yard|backyard|porch|veranda|roof|office|studio|basement|cellar|attic|pantry|lobby|"
                 r"lounge|nursery|library|gym|dining(?! ?(?:table|chair|room))|"
                 r"(?!(?:the|a|my|our|your|this|that|living|other|another|next|same|every|which|what|from|in|to|into|and|or) )[a-z]+(?: s)? room|"
                 r"bedroom (?:no |number )?(?:[03-9]|[1-9]\d+|zero|three|four|five|six|seven|eight|nine|ten)|(?:third|fourth|fifth) bedroom")
NAMES = [("KITCHEN", r"kitchen(?: room)?"),
         ("BEDROOM_1", r"bedroom (?:no |number )?(?:1|one)|first bedroom|master bedroom|main bedroom"),
         ("BEDROOM_2", r"bedroom (?:no |number )?(?:2|two)|second bedroom"),
         ("HALL", r"hall(?: room)?|living room|drop table|home"),
         ("OTHER", UNKNOWN_ROOMS), ("BEDROOM", r"bedroom")]                 # in this order: a plain "bedroom" does not say which one

NOT = (r"\w+n't|don t|dont|cant|wont|shouldnt|cannot|not|no|never|none|neither|nor|except|without|instead|(?:other|rather) than|apart from|anything but|"
       r"second thoughts?")
MANY = r"twice|thrice|times|blocks|cubes|items|objects|ones|everything|all|both|couple|pair|several|few|many|bedrooms"
NUMBER = NUMBERS.replace(" ", "|") + r"|0|0\d+|[2-9]|[1-9]\d+"
QUESTION = r"is|are|was|were|am|did|do|does|has|have|had|where|what|who|why|when|which|how|whats|wheres"
OTHER_ACTIONS = (r"stop|cancel|abort|wait|pause|quit|forget|ignore|undo|clean|wash|wipe|sweep|paint|throw|push|kick|hit|smash|(?<!a )break|destroy|burn|cut|"
                 r"count|hide|open|close|shut|lock|turn|switch|cook|eat|build|stack|rid|care|"
                 r"(?<=\S )(?<!you )look(?! (?:in|on|inside|under|near|behind|around|there|here)\b)")    # "... and look at it", not "look on ..."
NO_THING = r"rest|break|nap|help|hand|favou?r|lift|hug|smile|chance|look"            # "I need a rest, bring me ..."
MOMENTS = (r"morning|noon|afternoon|evening|midnight|night(?! (?:stand|table))|seconds|moments?|bit|minutes?|hours?|weeks?|weekends?|months?|years?|"
           r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|birthday|holidays?|(?:breakfast|lunch|dinner|supper)(?! (?:table|area|box))")
TIMES = (r"until|till|after|before|when|whenever|while|once|every|daily|weekly|hourly|later|tomorrow|tonight|yesterday|already|always|if|unless|time|"
         rf"(?:again|over) and (?:again|over)|{MOMENTS}")                   # a time or a condition
MANNERS = (r"please|kindly|pls|plz|just|also|really|simply|quickly|immediately|urgently|carefully|gently|slowly|safely|(?<!the )right now|now|maybe|"
           r"perhaps|possibly|be careful|(?:that|it) would be (?:great|nice|good|lovely|perfect)|"
           r"this time|i (?:think|believe|guess)(?: that)?(?! you (?!(?:can|could|should|must|have|need|may)\b))")    # they change nothing: taken out first

CALLS = ("hey", "hi", "hello", "ok", "okay", "robot")
FIRST_NAMES = set(
    "alex alexa alice amit andrea andrew anil anita anjali anna arjun arthur asha ben bob carlos charles charlie chris christine daniel david deepak "
    "divya edward elena elizabeth emily emma eric eva fatima george hannah harry helen henry jack james jane jarvis jason jennifer jessica jim john "
    "jose joseph julia karen karthik kate kavya kevin kiran krishna lakshmi laura lisa lucas lucy maria marie martin mary max meera michael mike "
    "mohammed neha oliver olivia omar oscar paul peter pooja priya rachel rahul raj rajesh ravi robert rohit ryan sam samuel sanjay sara sarah siri "
    "sneha sofia sophie stephen steve sunil sunita suresh susan theo thomas tom varun victor vijay vikram william someone somebody".split())
NEVER_A_NAME = QUESTION + (r"|he|she|they|him|her|them|everyone|everybody|nobody|can|could|will|would|shall|should|may|might|must|let|make|"
                           r"say|tell|ask|repeat|write|type|translate")     # "Michael, bring me ..." is an order, "should we bring ..." is not
NO_NOUN = NEVER_A_NAME + (r"|or|but|because|as|since|though|although|however|whether|than|whose|whom|about|among|upon|within|during|his|their|these|those|each|"
                          r"be|been|very|quite|even|still|like|per|such|via|front|top")       # "the red cube but": cut off, not a thing called "but"
# What may stand between a verb and its block, and what a sentence without a verb may contain ("the red block from the kitchen please").
NOUNS = {"block", "cube", "item", "object"}
DETERMINERS = set("the a an that any this some my our your its one 1 whatever whichever".split())
DESCRIPTIONS = set("small little tiny big large wooden wood plastic coloured colored colour color nice single other another next last remaining same "
                   "only dark light bright".split())
FETCH = set("bring fetch get collect grab grasp catch take pick carry deliver retrieve find search need want".split())
WITH_A_WORD = {"give": {"me", "us"}, "pass": {"me", "us"}, "hand": {"me", "us"}, "return": {"with", "from"}, "come": {"with"}}
MOVE = set("move send transfer".split())                                    # a fetch only with "from" or with the hall as the goal
PUT = set("put place drop set".split())                                     # the same, and "in the kitchen" after it is a goal
LEAVE = set("leave keep sit lay release".split())                          # a fetch only with the hall as the goal
HANG = set("hang store stick".split())                                      # never a fetch, but the place after it is a goal
MOVERS = MOVE | set("bring take carry deliver give pass hand".split())      # "bring it in the kitchen" is a goal, "find it in the kitchen" is not
GO = set("go come get drive head move walk run travel return navigate proceed hurry rush step".split())
VERBS = FETCH | MOVE | PUT | LEAVE | HANG | GO | set(WITH_A_WORD)
BETWEEN = set("me us here to from in at on with up out down back over for the s".split())
SMALL_WORDS = (NOUNS | DETERMINERS | DESCRIPTIONS | BETWEEN | FETCH | MOVE | PUT | LEAVE | GO | set(WITH_A_WORD) | set(COLOURS) | set(
    "and then of look hey hi hello ok okay robot you we i it here there s is are "
    "straight fast quick soon asap inside into onto towards toward table under by near".split()))
SHORT_FORM = (SMALL_WORDS - FETCH - MOVE - PUT - LEAVE - set(WITH_A_WORD) -
              set("i we is are s under by near look".split()))
HARMLESS = set("kind urgent today again too probably somewhere yes well so listen sir madam ji yaar bhai buddy bro dude mate dear man "
               "boss first yo great perfect fine cool alright".split())  # these may follow a request: they change nothing
HARMLESS_WORDS = "|".join(sorted(HARMLESS | set(CALLS)))
STATES = set("hungry thirsty tired exhausted sleepy sick ill unwell busy bored cold late sad happy ready here back home".split())    # "I am hungry, bring ..."
FRIENDLY = set("\U0001f64f\U0001f642\U0001f60a\U0001f600\U0001f603\U0001f604\U0001f601\U0001f605\U0001f602\U0001f609\U0001f60d\U0001f970\U0001f60e\U0001f917"
               "\U0001f44d\U0001f44c\U0001f44f\U0001f44b\U0001f64c\U0001f4aa\U0001f916\U0001f389\u2764\u2728\u263a")        # emoji that change nothing

A_THING_FOLLOWS = DETERMINERS | DESCRIPTIONS | OTHER_COLOURS | {"am", "is", "are"}      # what follows is a thing or a state, not a misspelled "don't"

# Places. ``places`` writes each as a preposition and one word: a room, "table", "#" for anything else, "#?" if it may be another room.
FURNITURE = set("almirah area armchair basket bathtub bed bench bin bookcase bookshelf box cabinet carpet chair chairs clock closet corner cot "
                "couch counter countertop cupboard curtain curtains desk dishwasher door doors doorway drawer drawers dresser entrance fan "
                "fireplace floor frame freezer fridge handle headboard heater holder hook hooks island lamp lamps ledge light lights mantel "
                "mantelpiece mantle mattress microwave mirror monitor nightstand oven painting photo picture pictures plant platform poster rack "
                "radiator rail railing refrigerator rod rods rug shelf shelves sideboard sill sink slab sofa stairs stand stool stove switch "
                "television trash tray trolley tub tv vase wall wardrobe window windows windowsill worktop".split())
FURNITURE_KINDS = FURNITURE | set("bedside big bottom breakfast center centre coffee computer dining dish dressing front glass large left little lower "
                                  "machine night right side small study top upper washing wooden".split())
WHERE = set("in on at inside under underneath beneath by near beside behind above below against around leftof".split())  # leftof: "to the left of"
BESIDE = WHERE - {"in", "on", "at", "inside"}
TOWARDS = set("to into onto towards toward".split())
ARTICLES = set("the a an my your our".split())                              # a thing must follow
UNFINISHED = ARTICLES | set("and so with its some i we".split())            # nobody ends a sentence with one of these
PREPOSITIONS = WHERE | TOWARDS | {"from", "lying", "for", "of"}               # "lying" stands for "that is in", "which is on", "kept at"
ADVERBS = set("over back down up out straight directly right".split())
AT_HOME = {"me", "us", "here", "table", "@HALL@"}                           # the only goals the robot has: "the table" is the drop table

_IS = (r"(?:(?:that|which)(?: is| s| are| sits| stands| lies| hangs| rests)?(?: there| still| right)?|thats|"
       r"(?:that |which )?(?:i|we|you) (?:left|kept|put|placed|saw|forgot))")
_LIES = (r"(?:lying|laying|located|kept|placed|sitting|standing|stored|situated|present|available|found|hanging|hung|resting|leaning|positioned|"
         r"mounted|displayed)")
_BLOCK = (rf"(?:(?:the|a|an|my|our|your|that|this|any|some) )?(?:(?:{'|'.join(COLOURS)}|{'|'.join(sorted(DESCRIPTIONS))}) )*"
          rf"(?:block|cube|item|object|{'|'.join(f'(?<={c} )one' for c in COLOURS)})")
_ROOM = r"(?:(?:the|my|our) )?(?:(?:first|second|master|main) )?(?:kitchen|bedroom)"
_SIDE = r"(?:(?:far|very|top|bottom|upper|lower|left|right|front|back) )*(?:left|right|top|bottom|front|back|rear|end)"
_NTH = r"(?:first|second|third|fourth|fifth|sixth|last)"
_ENTER = r"(?:as|when|once) you (?:enter|(?:walk|come|go|step|get) (?:in|into|inside|through))"
_DOOR = r"(?:door|doorway|entrance|entry|entryway)"
_WAY = r"(?:the )?(?:hallway|hall|corridor|passage|passageway|stairs?|staircase|stairway|steps|landing|door|doorway)"
SAME = [(re.compile(rf"\b(?:{words})\b"), plain) for words, plain in (       # other ways to say the same, one plain way for each
    (r"(hi|hey|hello) there(?! (?:is|are|was|were|s|(?:may|might|must|should|could|can|will|would) be|has|have|used to)\b)", r"\1"), (r"dear robot", "robot"), (r"the one (?:that|which) (?:is|s) (red|blue|green)", r"the \1 one"),
    (r"(?:trash|garbage|rubbish|litter) (?:can|bin)", "trash"), (r"either", ""), (r"and (?=(?:many |big )?(?:thanks|thank you)\b)", ""),
    (r"fro|frm|form", "from"), (r"bing|brng|birng|brign", "bring"), (r"pick p", "pick up"), (r"livingroom", "living room"), (r"teh|hte|da|d", "the"),
    (r"the near(?= (?:left |right )?(?:corner|end|side|wall|edge)\b)", "the"),
    (r"gimme", "give me"), (r"(bring|give|get|fetch|grab|hand|pass) be(?= (?:the|a|my)\b)", r"\1 me"),
    (r"as (?:fast|quick|quickly|soon) as (?:you (?:can|could)|possible)|at once|(?:right|straight) away", ""), (MANNERS, ""),
    (r"(?:and )?(?:thats|(?:that|this|it) (?:is|s|will be|would be)) (?:all|it)(?: for(?: today| me)?| (?:i|we) (?:need|want)(?:ed)?)?(?= thank| robot|$)", ""),
    (r"good (?:morning|afternoon|evening|day)|excuse me|sorry to (?:bother|disturb|trouble|interrupt) you|much appreciated|cheers", ""),
    (r"(?:with )?(?:many |big )?(?:thanks|thank you)(?: (?:very|so) much| a (?:lot|million|bunch))?(?: again| in advance)?(?: for (?:all )?your (?:help|time|work))?"
     r"(?! (?:for|to|very|so|a|again|in|your)\b)", ""),              # not "thank you for the red block"
    (rf"(?:(?:good|great|nice) (?:job|work|robot|boy|girl)|well done)(?= (?:{'|'.join(sorted(VERBS))}|and|then|can|could|i|we)\b|$)", ""),
    # the many ways to ask the robot become the plain order, the many ways to wish become "i want"
    (r"do you think you (?:can|could)|are you able to|(?:is|would) it (?:be )?possible (?:for you )?to|(?:is there )?any chance (?:that )?you (?:can|could)|"
     r"(?:i (?:was|am) )?wondering if you (?:can|could|would)|i would (?:appreciate it|be grateful) if you (?:can|could|would)", "can you"),
    (r"(?:if|when|whenever) (?:you (?:can|could)|possible)|"
     r"(?:if|when|whenever) (?:you (?:have|get|find) (?:the |a |some )?(?:time|moment|minute|second|chance)|you are (?:free|ready|able)|"
     r"you (?:don't|dont|don t|do not) mind|it (?:is|s) not too much (?:trouble|bother))"
     r"(?! (?:to|for|with|of|if|that|and)\b)", ""),                 # manners, not a condition
    (r"(?:(?:can|could|would) you )?(?:do (?:me|us) (?:a|this|one) (?:\w+ )?favou?r(?: and)?|"
     r"be (?:so kind(?: as to| to| and|$)|kind enough(?: to| and)))|your (?:next )?(?:task|job|mission) is to", "can you"),
    (r"(?:would|do) you mind (bring|fetch|collect|carry|pick)ing", r"\1"), (r"(?:would|do) you mind (get|grab)(?:t|b)ing", r"\1"),
    (r"(?:would|do) you mind taking", "take"), (r"where you (?:will |can |may )?find", "and find"),
    (r"(?:i|we) (?:want|need|would like)(?: for)? (?:you|someone|somebody)(?: to)?|you (?:have|need|ought|are) to|(?:make|be) sure (?:to|that you|you)|"
     r"(?:remember|try) to|(?:can|could|will|would|may) (?:you|someone|somebody|anyone|anybody)(?: try to)?|"
     r"(?<!wish )you (?:must|should|can|may|could|(?:will|shall)(?! (?:find|see)))", ""),
    (r"(?:can|could|may) (?:i|we) (?:have|get)|let (?:me|us) have", "bring me"),
    (r"(?:(?:i|we) (?:would (?:like|love)|want|need)|^would like)(?: to (?:have|get))?", "i want"),
    (rf"(?:i|we|you) (?:(?:will|can) )?(?:see|saw|find|found|left|lost|forgot|put|placed|kept|have|had) (?={_BLOCK})", "there is "),
    (r"let s|lets|let us", ""),                                    # "let's go get my block": people say it to the robot
    # where the block stands. "leftof" is "to the left of": with some verbs it says where the block is to go, so it keeps its own word
    (r"(left|right) hand|(counter|desk|cabinet|cupboard|fridge|shelf) top", r"\1\2"),
    (r"to (?:the|your|my) (?:(?:far|farthest|furthest|very|extreme) )?(?=(?:left|right)\b(?!(?: \w+)? of\b))", "to the "),
    (r"(?<!the )(?<!your )(?<!my )(?:directly|right|straight|slightly|exactly|all the way) (?=(?:in|on|at|inside|under|underneath|beneath|below|above|over|"
     r"behind|beside|by|near|next to|close to|closest|nearest|across|opposite|outside|in front of|against|between|to|into|from|left of|right of)\b)", ""),
    (rf"(?:{_IS} (?:{_LIES} )?|{_LIES} )(?:the )?(?:highest|lowest)(?! (?:to|from|by|on|at)\b)", ""),
    (rf"(?:{_IS} (?:{_LIES} )?)?(?:attached|fixed|stuck|taped|pinned|glued|tied) (?:to|on|onto)", "lying on"),
    (r"(?:the )?(?:closest|nearest|furthest|farthest|lowest|highest)(?: away)? (?:to|from|by|on|at)|"
     r"(?<!the )(?:closest|nearest|furthest|farthest)(?= (?:the|a|an|my|our|your|his|her|bedroom (?:\d|one|two))\b)", "near"),
    (rf"{_IS} (?:closer|nearer|further|farther)(?: away)? (?:to|from)", "lying near"), (r"(?:further|farther|(?:further |farther )?away) from", "to near"),
    (r"(?:closer|nearer) to(?! (?:me|us)\b)", "leftof"),            # "take the block closer to the window": the one there, or take it there?
    (rf"((?:me|us) .*\b(?:near|next to|by|beside|behind|under|above|against|around|left of|right of) (?:the |a )?(?:\w+ )?{_DOOR}) (?:in)?to "
     r"(?!(?:the )?(?:hall|living|drop|home)\b)", r"\1 near "),     # "bring me the block by the door to the garage"
    (r"(?:on|at|in) the same (?:side|wall|corner|end|shelf|row|level) as", "near"),
    (r"(?:way |right )?(?:(?:high|low)(?: up| down)?|(?:up|down) (?:high|low)) (?=(?:on|in|at|near|above|below|by|inside|under)\b)", ""),
    (rf"(?:{_IS} )?(?:the )?{_NTH} from (?:the )?{_SIDE}", ""), (rf"(shelf|drawer|row|hook) from (?:the )?{_SIDE}", r"\1"),
    (rf"(?:{_LIES} )?at (?:head|eye|waist|chest|knee|shoulder) (?:level|height)(?: height)?", "at the side"), (r"(?:hand|tea|dish|bath) (?=towels?\b)", ""),
    (r"to the (?:left|right)(?: side)? of", "leftof"), (r"(?<!the )(?:left|right) of", "near"),
    (r"to the (?:left|right)(?: side)?(?= (?:in|on|at|from|and|then|as|when|once|near|by|beside|next|close|above|below|under|behind|bring|get|fetch|take|"
     r"pick|grab|it)\b|$)", "leftof the side"),
    (rf"(door|doorway|entrance) (?:that |which )?(?:you|we|i) (?:came|come|entered|enter|walked|walk)(?: in| through| by| from)*", r"\1"),
    (rf"{_ENTER}(?: to)? (?={_ROOM}\b)", "in "),                                   # "on the left as you enter" is a place, "when you come in" a time
    (rf"(left|right|side|corner|wall|door) {_ENTER}(?:(?: to)? (?:the|this) (?:room|door|doorway|entrance))?(?! (?:the|this|that|my|our|a)\b)",
     r"\1"),
    (r"(?:(?:that|which) leads?|leading)(?: up| down| out)? (?:to|into)", "near"),
    (r"(?:next|close) to|in front of|(?:at|on|in) the (?:left|right)(?: side)? of", "near"),
    (r"opposite(?: to| of)?|across from|alongside(?: of)?|adjacent to|facing", "near"),
    (rf"between (?:two|2|three|3) (?=(?!and\b|{MOMENTS})[a-z]+)", "between the "),
    (rf"between (.+?) and (?!(?:then|it|another|the other|{'|'.join(sorted(VERBS))})\b)", r"near \1 near "), (r"between", "near"),
    (rf"(?:{OTHER_ACTIONS}|dust|flip|clear|sit|step|stand|climb|jump|lean|tread|walk|run|drive|go)(?: down| up| out)? (?:on|off|onto|over)"
     rf"(?= (?:{_BLOCK}|it)\b)|"
     rf"(?:get over|head(?: off| out| over)? for)(?= {_BLOCK}\b)|carry on with", "push"),    # "turn on the block", "sit down on the cube"
    (rf"(?<!the )(?<!a )(?<!my )(?<!this )(?<!that )(?:light|colou?r|single)(?: up| out)? (?=(?:{'|'.join(sorted(DETERMINERS | {'it'}))})\b)|"
     rf"(?:(?<=and )|(?<=then )|(?<=robot )|(?<=to )|^)(?:light|colou?r) (?=(?:{'|'.join(COLOURS)}) (?:block|cube)\b(?! from))",
     "push "),                                                      # "light the red block", not "a light red block"
    (rf"take (?:off|down|out)(?= {_BLOCK}\b)", "get"),
    (rf"(?<=\w )(table|{'|'.join(sorted(FURNITURE))}) with (?:(?:the|a|an|its|one|two|three|four|{'|'.join(sorted(DESCRIPTIONS | OTHER_COLOURS))}) )*"
     r"(?:legs|wheels|drawers?|doors?|mirrors?|lamps?|shelves|handles?|lights?|windows?)", r"\1"),    # one place, not two things
    (rf"(?:(?:set|head|take|start|go) (?:off|out) (?:for|to)|head for|(?:carry|continue|move|keep) (?:on )?(?:going )?to) (?={_ROOM}\b)", "go to "),
    (rf"turn(?: left| right)? (?=into {_ROOM}\b)", "go "),
    (rf"(?:leave|exit|(?:go|walk|step|get|move|run|head|drive) (?:out|outside)(?: of)?) (?={_ROOM}\b)", "go near "),    # the block is not there
    (r"drop off", "drop"), (r"out of|off of|(?<!switch )(?<!turn )off", "from"),
    (r"on behalf of", "for"),
    (r"(?:swing|stop|drop|pass|pop) by(?= (?:the|my|our|bedroom|kitchen)\b)", "go to"),
    (rf"(?:upstairs|downstairs) (?=(?:to|into|in) (?:{_ROOM}|(?:the )?(?:living room|hall))\b)", ""),
    (rf"(?:make|work|find|wend) (?:your|my|its|the) way|(?:get|take|bring|move|position|transfer) yourself(?! {_BLOCK})|"
     r"(?:take|make) a (?:quick )?(?:trip|walk|stroll|ride|run)|"
     r"(?:pop|nip|hop|dash|swing|stroll|roll|journey|venture|traverse|trek|climb|hike|wander|jog|march|race|skip|slide|scoot|sprint|progress|advance|"
     r"ascend|descend|hightail|amble|dart|stride|cross)"
     rf"(?= (?:(?:on|over|up|down|back|out|across) )*(?:to|into|over|by|down|up|in|towards?|through)\b)(?!(?: (?:up|down|over|out|in))+ {_BLOCK}\b)", "go"),
    (rf"(?:run|walk|drive|step|head|travel|navigate|proceed|rush)(?: (?:up|down|over|out|in))* (?=(?:{_BLOCK}|it)\b)|"
     r"(?<=and )(?:run|walk|drive|step)$", "push "),                # "run the red block"
    (rf"({'|'.join(sorted(GO))})((?: (?:on|over|back|out|up|down))*) (?:down|up|through|along|past|via|across|by) {_WAY}(?: (?:on|to) the (?:left|right))?"
     r"(?= (?:to|into|and|then|go)\b)", r"\1\2"),
    (rf"({'|'.join(sorted(GO))}) (through|past|by|via|across) ({_ROOM}(?: (?:no |number )?(?:\d|one|two))?) (?:and |then )+(?=(?:to|into) {_ROOM}\b)",
     r"\1 \2 \3 "),
    (r"(bring|take|carry) along", r"\1"), (r"(?:along|together) with|as well as", "and"),
    (r"through|via|past|along|across", "by"),
    (r"(?:side|cent(?:er|re)|middle|edge|corner|top|head|end) of (?:the )?(?=(?:drop )?table\b)", ""),
    (rf"(?:{_IS} (?:{_LIES} )?|{_LIES} |(?<=block )left |(?<=cube )left )(?:in|on|at|inside|from)", "lying"),
    (rf"(?:{_IS} (?:{_LIES} )?|{_LIES} |(?<=block )left |(?<=cube )left )(?=(?:{'|'.join(sorted(BESIDE))}|over)\b)", "lying "),     # "that is near"
    (r"(?<=block )which|(?<=cube )which|(?<=one )which", "that"), (r"to where (?:i|we) (?:am|are)(?! \w+ing\b)", "to me"),
    (r"(it|there) (?:should|must|might|may|will|could) be", r"\1 is"),
    (r"(?:have|take) a (?:quick )?look", "look"), (r"get (?:a )?hold of", "get"),
    (r"(?:look|search) (?:around )?for|locate|seek(?: out| for)?|hunt (?:down|for)|track down", "find"),
    (r"relocate|shift|transport", "move"), (r"obtain|procure|snatch|snag|scoop(?: up)?", "get"), (r"serve", "give"),
    (rf"(?:check(?= (?:(?!and |then )\S+ ){{0,6}}?(?:kitchen|bedroom)\b)|find(?= (?:the |my )?(?:\w+ )?(?:kitchen|bedroom) (?:\S+ ){{1,3}}?(?:and|then)\b)|"
     rf"search|visit|enter|reach|approach) (?=(?:the|my|our|your|bedroom|kitchen|first|second|master|main)\b)(?!{_BLOCK}\b)(?!(?:\S+ ){{1,8}}?for {_BLOCK})"
     r"(?=.* (?:bring|fetch|get|grab|grasp|catch|take|pick|collect|find|retrieve|carry|deliver|give|pass|hand|return|come)\b)", "go to "),
    (rf"(?:look|search|check|scan) (?:(?:in|inside|through|around|at|on) )?((?:(?!and |then |to )\S+ ){{1,8}}?)for (?={_BLOCK})", r"go to \1find "),
    (rf"({_BLOCK}(?: (?!and |then )\S+){{0,8}}?) (?:(?:needs|has|ought|must|should) (?:to )?be (?:brought|fetched|taken|carried|delivered|given|"
     r"handed|passed)|(?:goes|belongs)(?= (?:in|on|at|into|onto|inside|back)\b)|goes(?= to\b))", r"\1 bring it"),
    (rf"({_BLOCK}(?: (?!and |then )\S+){{0,8}}?) (?:(?:needs|has|ought|must|should) (?:to )?be (?:moved|put|placed)|(?:needs|has) to go)", r"\1 move it"),
    (rf"(i want {_BLOCK}(?: (?!and |then |that )\S+){{0,8}}?) (?:to be )?(?:brought|fetched|taken|carried|delivered|given|handed|collected|retrieved|"
     r"picked up)", r"\1 bring it"),
    (rf"i want ({_BLOCK}(?: (?!and |then |that )\S+){{0,8}}?) (?:to be )?(?:moved|put|placed)", r"\1 move it"),
    (rf"(?:a|one|1) (?:quick |split )?second(?= (?:from|and|then|to|for|in|so|{'|'.join(sorted(VERBS))})\b|$)", "a moment"),
    (rf"((?:{'|'.join(sorted(GO))})(?: \w+)? (?:to|into|in) {_ROOM}(?: (?:no |number )?(?:\d|one|two))?) (?:upstairs|downstairs)", r"\1"),
    (r"(?<!from )(?:outside|upstairs|downstairs|somewhere else|elsewhere|away)|(?<=\bit )out$", "to outside"),
)]


class Refused(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def letters(text):
    """Lower-case letters and digits, and a comma where the sentence pauses. Letters of another alphabet and signs become "?", friendly emoji nothing."""
    t = unicodedata.normalize("NFKD", text.lower())
    t = re.sub("[\u2018\u2019\u02bc\u2032`\u00b4]", "'", t)                 # phones type a curly apostrophe: don\u2019t
    t = re.sub(r"(?<![a-z0-9])'(?!(?:m|re|ll|ve|d|s)\b)|'(?![a-z0-9])", " ", t)    # quotation marks, not "i 'd like"
    t = re.sub("[-=]+>|[\u2192\u21d2\u2794\u279c\u27a1]", " to ", t)          # "kitchen -> hall"
    t = re.sub(r"(?<=\s)-+(?=\s)", ",", t)                                  # "Taylor - bring me ..."
    t = re.sub(r"\.{2,}", " ", t)                                           # "dnt ... bring": no clear pause
    out = []
    for c in t:
        kind = unicodedata.category(c)
        out.append(c if c in "abcdefghijklmnopqrstuvwxyz0123456789'" else "," if c in ",.;:!?\u2013\u2014" else " " if c in FRIENDLY else
                   "" if kind[0] == "M" else " " if c.isascii() or kind[0] in "PZC" or kind == "Sk" else "?")    # M: accents, Sk: skin tones
    return re.sub(r"(?<=[a-z0-9'])(?=\?)|(?<=\?)(?=[a-z0-9'])", " ", "".join(out))


def pauses(text):
    """The words after which a new sentence starts: "Taylor, bring ...", "Taylor can you bring ...", "I fell asleep please bring ..."."""
    t = " ".join(letters(text).split())
    return set(re.findall(r"([a-z0-9]+)(?= ?,| (?:can|could|would|will|may) (?:you|i|we)\b)", t) +
               re.findall(r"\b(?:i|we|my|our) (?:[a-z0-9]+ )+?([a-z0-9]+)(?= (?:please|kindly|pls|plz)\b)", t))


def normalise(text):
    """Lower-case words with single spaces, one plain way for everything that can be said in several."""
    t = letters(text).replace(",", " ")
    t = re.sub(r"'s\b", " s", t)
    t = re.sub(r" ?'(m|re|ll|ve|d)\b", lambda m: " " + {"m": "am", "re": "are", "ll": "will", "ve": "have", "d": "would"}[m.group(1)], t)
    t = re.sub(r"\b(?:1st|2nd|3rd|[4-9]th)\b", lambda m: "first second third fourth fifth sixth seventh eighth ninth".split()[int(m.group()[0]) - 1], t)
    t = re.sub(r"\b(red|blue|green)(block|cube)\b", r"\1 \2", t)            # redblock
    t = re.sub(r"\bbed ?room(?=\d)", "bedroom ", " ".join(t.split()))       # bedroom2
    t = re.sub(r"\ball right\b", "ok", t.replace("bed room", "bedroom"))
    t = re.sub(r"\b(?!mush|bed|living)([a-z]{3,})room\b", r"\1 room", t)    # laundryroom
    t = re.sub(r"\b(block|cube) you find\b", r"\1", t)
    t = re.sub(r"\b(first|second|master|main) (and|or) (the )?(?=(?:first|second|master|main) bedroom)", r"\1 bedroom \2 \3", t)
    for words, plain in SAME:
        t = " ".join(words.sub(plain, t).split())
    return t


def rooms_named(t):
    for name, names in NAMES:
        t = re.sub(rf"\b(?:{names})\b", f"@{name}@", t)                     # "the kitchen" -> "the @KITCHEN@"
    return t


def unknown(word):
    return word not in SMALL_WORDS and word not in PREPOSITIONS and not word.startswith(("@", "#"))


def stranger(words, i):
    """Has the word at position i no job in a request? "man" and "robot" have one as a name, not in "the man"; "is" has one after the block, not in "we are"."""
    w, before = words[i], words[i - 1] if i else ""
    if w in ("is", "are", "s"):
        return not (before in NOUNS or before in COLOURS or before in ("it", "there", "here", "this", "that", "one") or is_place(before))
    if w in CALLS or w in HARMLESS:                                         # "find the other robot"
        return before in DETERMINERS - {"my", "one"} | {"other", "another"}
    return unknown(w)


def opening(words):
    """The position of the first word after "hey robot", "yes", "my dear" and the like."""
    return next((i for i, w in enumerate(words) if w not in CALLS and w not in HARMLESS and w not in ("my", "little", "and")), 0)


def is_place(word):
    return word.startswith(("@", "#")) or word == "table"


def tells_when(words, i, kinds=TIMES):
    return re.match(rf"(?:{kinds})\b", " ".join(words[i:i + 2]))


def acts(words, i):
    """Is the word before position i a verb? "inspect it", "lift the lid", but not "the chair the red block"."""
    if words[i:i + 1] and words[i] in ("the", "a", "an", "my", "this", "that"):
        return not re.match(rf"{_BLOCK}\b", " ".join(words[i:]))
    return words[i:i + 1] and words[i] in ("it", "them", "me", "us")


def in_a_name(words, k, j):
    """Does the word at position k go on with the name of a place that starts at position j: "the light switch", "level 3", not "the lamp stop"?"""
    w, before = words[k], words[k - 1]
    if w == "s":                                                            # "my neighbour's"
        return k > j
    if w in COLOURS:                                                        # "the red sofa", "the red coffee table"
        return bool((FURNITURE_KINDS | {"table"}) & set(words[k + 1:k + 2]))
    if not unknown(w) or tells_when(words, k):
        return False
    if re.fullmatch(NUMBER, w):
        return before in ("level", "number", "row", "shelf", "drawer", "rack", "floor")
    if k > j and re.fullmatch(NUMBER, before):                              # "level 3 dance"
        return False
    return not re.fullmatch(OTHER_ACTIONS, w) or before in (DETERMINERS | DESCRIPTIONS if k == j else ("wall", "power", "fan", "lamp"))


def places(words):
    """Write every place as a preposition and one word: "near the glass on the baby chair in the kitchen" -> "near # on # in @KITCHEN@".

    A thing in such a place only says where the block is or goes. Everything outside the places must be a word the planner knows.
    """
    out, i = [], 0
    while i < len(words):
        w, i = words[i], i + 1
        if (w == "over" and out and (out[-1] in NOUNS | {"one", "it", "lying", "is", "s"} or is_place(out[-1])) and
                re.match(r"(?:the|a|an|my|our|your|@\S+)\b", " ".join(words[i:]))):
            w = "above"                                                     # "the block over the sink", not "bring it over"
        out.append("in" if w == "of" and out and is_place(out[-1]) else w)  # "the table of the kitchen"
        if w not in PREPOSITIONS or w == "lying" and words[i:i + 1] == ["over"]:
            continue
        if w in TOWARDS and words[i:i + 1] and words[i] in WHERE:
            out.append("#")                                                 # "to near the sofa", "to under the desk": to a place
            continue
        j = i
        while j < len(words) and (words[j] in DETERMINERS | DESCRIPTIONS | ADVERBS or
                                  words[j - 1] in DETERMINERS and re.fullmatch(NUMBER, words[j])):    # "near the two lamps"
            j += 1
        k = j                                                               # words[j:k]: the name of the place
        while k < len(words) and in_a_name(words, k, j):
            k += 1
        described, then = set(words[i:j]) - DETERMINERS, words[k] if k < len(words) else ""
        if then.startswith("@"):                                            # one of the rooms, perhaps with furniture: "the kitchen counter"
            first = end = run = k + 1 + (words[k + 1:k + 2] == ["s"])       # "the kitchen's top drawer"
            while run < len(words) and words[run] in FURNITURE_KINDS and not (run == first and words[run] == "switch"):
                run += 1                                                    # not in "go to the kitchen switch the red one"
                end = run if words[run - 1] in FURNITURE else end           # any other word there has no job: "from the kitchen tomorrow"
            table = words[run:run + 1] == ["table"]                         # "the kitchen table", "the kitchen coffee table"
            if end > first or table:
                out += ["#" if run > first else "table", "of" if w in BESIDE and words[end - 1] in ("door", "doorway", "entrance") else "in"]
            out.append("@OTHER@" if k > j and then != "@BEDROOM@" else then)    # "the neighbour's kitchen" is not ours
            i = run + 1 if table else end if end > first else k + 1
            if re.match(r"(?:and|or) (?:the |my |our )?@", " ".join(words[i:])):
                words = words[:i] + [w] + words[i + 1:]                     # "from the kitchen and the hall": from both
        elif then in NOUNS or then in COLOURS or k > j and then != "table" and set(words[j:k]) <= OTHER_COLOURS or tells_when(words, k, MOMENTS):
            pass                                                            # "for the red block", "in yellow", "in the early morning"
        elif w == "to" and out[-2:-1] and (out[-2] in ("want", "need") or out[-2] in GO and i == j < k and not (FURNITURE | {"outside"}) & set(words[j:k])):
            pass                                                            # "I want to watch tv", "go to sleep"
        elif k > j:
            verb = w == "to" and out[-2:-1] and out[-2] not in MOVERS or w == "for" and words[j].endswith("ing")
            verb = verb and i == j and k == j + 1 and then in ("it", "them", "the", "a", "an", "my")
            k -= bool(verb or (k > j + 1 or i == j) and acts(words, k))  # "to inspect the block", "from the shelf inspect it"
            if words[k:k + 1] != ["table"] and not re.fullmatch(NUMBER, words[k - 1]):    # "near the window tidy up", but "the couch side table", "shelf 2"
                k = next((x + 1 for x in range(k - 1, j - 1, -1) if words[x] in FURNITURE), k)
            if k > j:
                i = k + (words[k:k + 1] == ["table"])                       # "the coffee table"
                out.append("#" if (FURNITURE_KINDS | {"table"}) & set(words[j:i]) else "#?")       # "#?": perhaps another room, "the patio deck"
        elif then == "table":
            more = words[k + 1:k + 2] and words[k + 1] in FURNITURE         # "the table lamp"
            out.append("#" if described or more else "table")               # "the other table" is not the drop table
            i = k + 1 + bool(more)
        elif words[j - 1] in ("the", "a", "an", "my", "our", "your", "its") and then in VERBS or then == "robot":
            out.append("#")                                                 # "in its place", "in my hand"
            i = k + 1
        elif described or w not in ("for", "of") and words[i:i + 1] and words[i] in ("it", "that", "this", "there", "you"):
            out.append("#")                                                 # "at your right", "to the other", "on it", "from over there"
            i = max(j + (then == "there"), i + 1)
    return out


def clauses(text, words):
    """The positions in ``words`` where a clause starts after a pause: a comma, "please", "can you"."""
    found = set()
    for m in list(re.finditer(r"(?i)(?<!\.)[,.;:!?\u2013\u2014](?!\.)|(?<=\s)-+(?=\s)|"
                              r"\b(?=(?:please|kindly|pls|plz|(?:can|could|would|will|may)\s+(?:you|i|we))\b)", text))[:12]:
        rest = places(rooms_named(normalise(text[m.end():])).split())
        if rest and words[-len(rest):] == rest:
            found.add(len(words) - len(rest))
    return found


def find_object(words, pauses=()):
    """What is said of the block: (its colours, is a block named, the position of the verb that asks for it or None,
    does a word the planner does not know describe it, is a second block meant: "the cube next to the red one", "drop the red block and get a cube")."""
    used, named, verbs, strange, landmark, second = set(), False, [], False, False, False
    for i, w in enumerate(words):
        if w not in NOUNS and not (w == "one" and i and words[i - 1] in COLOURS):
            continue
        j, known = i - 1, len(used)                                         # back over "the small red" in "the small red block"
        while j >= 0 and (words[j] in COLOURS or words[j] in DESCRIPTIONS):
            used |= {j} if words[j] in COLOURS else set()
            j -= 1
        k = j
        while k >= 0 and words[k] in DETERMINERS:
            k -= 1
        if k >= 0 and words[k] in WHERE | {"from", "lying"} and words[max(k - 1, 0):k + 1] != ["look", "at"]:
            landmark = True
            continue
        if (j >= 0 and unknown(words[j]) and words[j] not in HARMLESS and not re.fullmatch(QUESTION, words[j]) and
                words[max(j - 1, 0)] not in ("give", "pass", "hand") or
                words[i + 1:i + 2] == ["of"] and words[i + 2:i + 3] and words[i + 2].startswith("#")):
            strange = True                                                  # "the lego block", "a block of cheese", not "give Taylor red block"
        after = re.match(rf"(?:(?:that|which) (?:is |s )?|in |of )?(?:colou?r )?(red|blue|green)"
                         rf"(?= (?:from|in|on|and|then|to|is|for|near|by|{HARMLESS_WORDS})\b|$)", " ".join(words[i + 1:]))
        if after:                                                           # "the block that is red"
            used.add(words.index(after.group(1), i + 1))
        second |= known == len(used) > 0 and bool(set(words[k + 1:j + 1]) & {"a", "an", "any", "some", "one", "1"})
        named = True
        verbs.append(governed(words, j))
    for i, w in enumerate(words):                                           # "bring it", "i want a red block, can you get me one"
        if w in ("it", "one"):
            verbs.append(governed(words, i - 1))
    verbs = [j for j in verbs if j is not None]
    asked = next((j for j in verbs if is_order(words, j) and introduced(words, j, pauses) and
                  (j == verbs[0] or words[j - 1] not in ("and", "then"))), None)
    if not named and "it" in words:                                         # "it" is a block if nothing else is named: not in "find the charger and bring it"
        named = not any(unknown(w) and w not in HARMLESS for w in words) and not re.search(r"#.* it\b", " ".join(words))
    return {words[i] for i in used}, named, asked, strange, landmark and named or second


def governed(words, j):
    """The position of the verb in front of j that asks for what follows, or None. Walks back over "me", "from the kitchen" and the like."""
    passed = set()
    while j >= 0 and words[j] in DETERMINERS:
        j -= 1
    if j >= 0 and words[j] in PREPOSITIONS - {"for"}:                       # "bring me to the block", "look at it": here the block is a place
        return None
    while j >= 0 and (words[j] in DETERMINERS | BETWEEN | WHERE or is_place(words[j])):
        passed.add(words[j])
        j -= 1
    if j < 0:
        return None
    home = "@HALL@" in words
    if words[j] in WITH_A_WORD:
        asks = passed & WITH_A_WORD[words[j]] or re.search(r"\b(?:to (?:me|us|table|@HALL@)|here)(?= |$)", " ".join(words))
    elif words[j] in PUT | MOVE | LEAVE:                                    # with "from the kitchen" or the hall as the goal: see ``read``
        asks = home or words[j] not in LEAVE
    else:
        asks = words[j] in FETCH
    return j if asks else None


def follow(words, asked):
    """(goals, rooms, beside, from_hall): where the block is to go, the rooms it may be in, the rooms it is only near, and whether it is said to be in the hall.

    Reads the sentence from left to right. What a place means depends on its preposition, on the verb before it, and on the place it follows:
    "from the counter in the kitchen" is one place, "to me in the kitchen" is one goal.
    """
    goals, rooms, beside, doors, trips, unsure, chain, from_hall, left = [], [], [], [], [], [], [], False, False
    verb = role = last = ""                         # role of the place that ends just before this word: from, lying, lies, trip, goal, unsure
    i = 0
    while i < len(words):
        w, spot = words[i], words[i + 1] if i + 1 < len(words) else ""
        if w in VERBS:
            goals += ["#"] * left                                           # "drop it and bring me the red block"
            verb, left = w, w in LEAVE or w in PUT | MOVE and spot in ("it", "and", "then", "")     # "... and leave it", "... and put it": where?
        back = i - 1
        while back >= 0 and words[back] in ADVERBS:
            back -= 1
        before = words[back] if back >= 0 else ""
        if w not in PREPOSITIONS or not (is_place(spot) or spot in ("me", "us") and w in TOWARDS | {"for"}):
            if w == "with" and role == "trip":                              # "go to the sofa with the red block"
                goals += trips[-1][1]
            if (w == "there" and verb in MOVERS | PUT | LEAVE | HANG and before not in ("is", "s", "are") or
                    w == "back" and verb in (MOVERS | PUT) - {"bring"} and spot not in PREPOSITIONS):
                unsure.append("#")                                          # "take the red block from the kitchen there", "... and take it back"
            role = ""
            if w in ("here", "me", "us", "@HALL@") and before != "help":
                goals.append(w)
                role, left = "goal" if w in ("here", "@HALL@") else "", False
            elif w.startswith("@"):                                         # "the kitchen's red block", "go kitchen and bring ..."
                rooms.append(w)
                near = [x for x in words[max(i - 4, 0):i] if x not in DETERMINERS and x not in ADVERBS - {"back"}]
                role = "trip" if near[-1:] and near[-1] in GO else "lies"
                trips += [(i, [w])] if role == "trip" else []
                if verb in MOVERS | {"want", "need"} and near[-1:] in (["it"], ["back"]):
                    unsure.append("#")                                      # "take it kitchen": from there, or to there?
            last, i = w, i + 1
            continue
        if w == "of":                                                       # "near the kitchen door": on which side of it?
            doors.append(spot)
            last, i = spot, i + 2
            continue
        whole = role and not last.startswith("@")                           # the place before this one does not end with a room
        if w in ("from", "lying") or before == "lying":
            if role == "trip" and last.startswith("#"):                     # "go to the sofa from the kitchen with the block", "... and bring me it"
                (goals if words[i + 2:i + 3] == ["with"] else rooms).append(last)
            role = w if w == "from" else "lying"
        elif before in GO and w != "for" or role == "trip" and w in TOWARDS or role == "trip" and whole:
            rooms += [spot] * (last.startswith("@") and spot == "#?")       # "go to the kitchen to the patio deck and ..."
            trips += [(i, [])] if role != "trip" else []
            trips[-1][1].append(spot)
            role = "trip"
        elif w in TOWARDS or w == "for" or role == "goal":
            if verb in PUT | LEAVE | HANG and spot == "@HALL@" and last.startswith("@") and "it" not in words[:i]:
                rooms += [x for x in chain if not x.startswith("#")]                     # "put the block in the kitchen on the drop table"
                goals = [g for g in goals if g not in chain]
            role = "goal" if w != "for" or spot not in ("me", "us") else ""
        elif whole and w == "on" and spot == "@HALL@":                      # "put the block that is on the chair on the drop table"
            role = "goal"
        elif whole:
            if verb in PUT | LEAVE | HANG or w == "leftof" and verb in MOVERS:    # "put the block from the counter in the kitchen": which is it?
                unsure.append("#")
        elif verb not in GO - FETCH and (
                last in ("and", "then") and (words[max(i - 2, 0)].startswith("@") or words[max(i - 2, 0)] in NOUNS | {"it", "one"}) or
                last == "it" and words[max(i - 2, 0)] in ("and", "then")):
            unsure.append("#")                                              # "take the block from the kitchen and on the sofa": a word is missing
            role = "unsure"
        elif (verb in PUT | LEAVE | HANG or verb in MOVERS | {"want", "need"} and before == "it" or     # "bring it in the kitchen", "i want it in the kitchen"
              last == "back" and w in WHERE - BESIDE and (verb in FETCH | MOVERS or not {"there", "is", "s"} & set(words))):
            role = "goal"                                                   # "i want it back in the kitchen"
        elif w == "leftof" and (verb in MOVERS or role) or verb in MOVERS and spot.startswith("#") and (
                role == "from" or role and w in ("on", "in", "inside", "under")):
            unsure.append("#")                                              # "take the block from the kitchen under the sofa": there, or to there?
            role = "unsure"
        else:
            role = "lies"
        if role == "goal":
            goal = spot if w not in BESIDE else "#"                         # beside the drop table is not on it
            chain = chain + [goal] if goals and goals[-1] == last else [goal]
            goals.append(goal)
            left = False
        elif spot.startswith("@"):
            if spot == "@HALL@":
                from_hall |= role == "from"
            else:
                (beside if w in BESIDE else rooms).append(spot)             # near the kitchen is not in the kitchen
            if w in BESIDE and verb in MOVERS and not whole:                # "go to bedroom 1 and take the red block by the kitchen": there, or to there?
                unsure.append("#")
        last, i = spot, i + 2
    ours = [at for at, spots in trips if any(x.startswith("@") for x in spots)]
    for at, spots in trips:
        if asked is not None and asked < at and not set(words[at:]) & FETCH:
            goals += spots                                                  # "take the block and go to the sofa": that is where it is to go
        elif spots == ["#?"] and ours and ours[0] < at:
            rooms += spots                                                  # "go to the kitchen, go to the patio deck and bring me ..."
    rooms = rooms or doors
    if not set(goals) & AT_HOME and (rooms or not beside):
        goals += unsure
    left = left and asked is not None and not breaks_off(words[-3:])        # "... and put it": where?  "... and put it on the": cut off
    return goals + ["#"] * left, list(dict.fromkeys(rooms)), beside, from_hall


def receiver(words):
    """Who gets the block, if it is somebody else: "give Taylor the red block", "bring the man in the kitchen a cube"."""
    for i, w in enumerate(words):
        if w not in FETCH | MOVE | set(WITH_A_WORD) or w in ("need", "want"):
            continue
        j = i + 1
        while j < len(words) and words[j] in DETERMINERS | ADVERBS:
            j += 1
        k = j
        if words[j:j + 1] and words[j].startswith("@") and re.match(r"(?:the|a|an|my) \S", " ".join(words[j + 1:])):
            return words[j].strip("@").replace("_", " ").lower()            # "bring the kitchen the red block", not "bring the kitchen's red block"
        while k < len(words) and unknown(words[k]) and not re.fullmatch(QUESTION, words[k]):
            k += 1
        while k + 1 < len(words) and words[k] in PREPOSITIONS and is_place(words[k + 1]):
            k += 2
        if k > j and re.match(rf"{_BLOCK}\b", " ".join(words[k:])):
            return " ".join(x for x in words[j:k] if unknown(x))
    return ""


def is_order(words, j):
    """Is the verb at position j an order to the robot, or a wish of the person? Not in "Taylor will bring", "did you get", "the man in the hall bring"."""
    said, verb = words[:j], words[j]
    who, last = ([""] * 2 + said)[-2:]
    if last in GO | {"and", "then"}:                                        # "find and get", "go to the kitchen and get": as "find" and "go"
        k = next((i for i in range(j - 1, -1, -1) if words[i] not in ADVERBS | PREPOSITIONS | {"and", "then"} and not is_place(words[i])), 0)
        if words[k] in VERBS:
            return is_order(words, k)
    if last in ("i", "we"):
        right = verb in ("want", "need")
    elif last == "to":                                                      # "go to get", "go to the kitchen to get", "help me to get"
        right = who in GO or is_place(who) or said[-3:-1] == ["help", "me"]
    elif last in ("me", "us"):                                              # "help me get", "the red block is for me bring it"
        right = who == "help" or who in PREPOSITIONS
    elif last == "you":                                                     # "you bring": not "did you bring", "imagine you bring"
        right = who in ("", *CALLS) and verb not in ("want", "need")
    elif verb in ("want", "need"):
        right = last in ("", "and", *CALLS) or last in HARMLESS
    else:
        right = last not in DETERMINERS - {"one"} | {"is", "are", "s"}
    return right


def addressed(rest):
    """May a name stand before these words? "Michael, go to ...", "Michael, the red block is in ...", not "dust the red block and bring it"."""
    if rest[0] in VERBS | {"i", "we", "there"} | set(CALLS):
        return True
    if rest[0] in PREPOSITIONS:                                             # "Michael, in the kitchen is ...", not "dance in the kitchen and bring me ..."
        return not {"and", "then"} & set(rest)
    return bool(re.match(rf"(?:it|{_BLOCK}) (?:is|s)\b", " ".join(rest)))


def introduced(words, j, pauses):
    """May the words before the request at position j stand there? The unknown ones may be a name, or a remark: "I am hungry, bring me ...".

    A remark is a clause of its own: a pause, "please" or "can you" follows it. Without one, "I helped my flatmate get me the red block" and "I am gonna
    get the red block" look the same, so only "I am hungry bring ..." and "I want to watch tv bring ..." are understood.
    """
    strangers = [i for i in range(j) if stranger(words, i)]
    start = opening(words)
    if strangers[:1] == [start] and not re.fullmatch(NEVER_A_NAME, words[start]) and (
            words[start] == "help" and words[start + 1] in ("me", "us") or
            addressed(words[start + 1:j + 1]) and (words[start] in FIRST_NAMES or start + 1 in pauses)):
        strangers = strangers[1:]                                           # "Michael, bring me ...", "help me get ..."
    if not strangers:
        return True
    first = next((w for w in words if w not in CALLS and w not in HARMLESS), "")
    if first not in ("i", "we", "my", "our", "the", "there", "it", "this") or any(words[i - 1] in NOUNS for i in strangers):
        return False
    for k in range(strangers[-1] + 1, j + 1):                               # may the request start here: "go to the kitchen and get ..."?
        clause = k in pauses or re.search(rf"\b(?:am|is|are) (?:{'|'.join(STATES)}|@HALL@|(?:in|on|at) \S+)$|"
                                          r"\bwant to \w+ (?:tv|television)$", " ".join(words[:k]))
        if words[k] in VERBS and clause and is_order(words, k):
            return not any(words[i].startswith("@") and words[i] != "@HALL@" and    # "my mother is in the kitchen, bring me ...": the block is not
                           not NOUNS & set(words[max((n for n in strangers if n < i), default=i):i]) for i in range(k))
    return False


def maybe_a_no(words, pause):
    """The unknown word that may be a misspelled "don't", or "no" in another language: "dnt bring ...", "can you dnt bring ...", "nahi, dnt go and bring ...".

    It stands at the start or right before a verb. It is a name or part of a remark if a pause follows it, if it is a common first name, or where only a
    thing can stand: "Taylor, bring me ...", "john bring me ...", "I am hungry bring me ..."."""
    start, people = opening(words), {"i", "we", "you"}
    for i, w in enumerate(words):
        before, after = words[i - 1] if i else "and", next((x for x in words[i + 1:] if x not in HARMLESS), "")
        if w in PREPOSITIONS and (i == start and after in VERBS | people or                # "against bring ...", "on bring ...", not "come in, bring ..."
                                  after in VERBS and w not in ("to", "in", "inside", "by", "around", "above") and not (w == "on" and before in GO)):
            return w
        if (unknown(w) and w not in HARMLESS | FIRST_NAMES | pause | {"help", "side"} and before not in A_THING_FOLLOWS and
                (i == start or after in VERBS and not (w in FURNITURE and before not in people | {"and", "then"}))):
            return w
    return ""


def breaks_off(words):
    """Is something missing: "take the red block from the kitchen to the", "... and the", "put it near and ..."? Not "bring it in"."""
    end = words[:-1] if words[-1] in ("is", "are", "s") and words[-2:-1] and words[-2] in ("it", "that") else words
    before, last = ([""] + end)[-2:]
    thing = before in NOUNS or before[:1] == "@"
    if (last in UNFINISHED or before in ("and", "so") and last in ("then", "it", "you", "this", "that") or
            last == "that" and end != words or                                                      # "get the red block which is"
            last in ("that", "this", "any", "it", "you", "is", "are", "s") and thing or             # "... from the kitchen it is", not "bring me that"
            last in ("in", "by") and before[:1] in ("@", "#")):                                     # not "bring it in", "come by"
        return True
    for i, w in enumerate(words):
        thing = w in ARTICLES or w in DETERMINERS and words[max(i - 1, 0)] in ("and", "or", "with")      # one must follow
        if thing and (i + 1 == len(words) or words[i + 1] in PREPOSITIONS):                              # "... to the near the window", "... and one"
            return True
        j = i + 1
        while w in PREPOSITIONS and j < len(words) and words[j] in DETERMINERS | DESCRIPTIONS | set(COLOURS):
            j += 1
        if (w in PREPOSITIONS and words[j:j + 1] in ([], ["and"], ["then"], ["or"]) and
                (j > i + 1 or w not in ("in", "inside", "by", "around", "above") and not (w == "on" and words[max(i - 1, 0)] in GO))):
            return True
    return False


def several(s):
    """Is a second block named: "the red block and the cube", "... and another", "... with the other one"?"""
    more, place = "|".join(DETERMINERS | DESCRIPTIONS | set(COLOURS) | {"then"}), "|".join(PREPOSITIONS)
    return re.search(rf"\b(?:block|cube|item|object|one)(?: (?:{place}) [#@]\S*)* (?:and|or|plus|with|then) (?:(?:{more}) )*"
                     rf"(?:block|cube|item|object|one|other|another|this|that)(?= (?:{place}|it)\b|$)", s) or re.search(
                     rf"\b(?:block|cube|item|object|one)\b.* (?:another|other)\b|\b(?:and|or|plus|with) (?:what|whatever|whichever)\b(?! {_BLOCK})", s)


def noun_after(words, i):
    """The word after position i that is not "the", "my", "small" and the like: "hammer" after "get me the small hammer", or ""."""
    i += 1 + (words[i:i + 2] == ["pick", "up"])
    return next((w for w in words[i:] if w not in DETERMINERS | DESCRIPTIONS | {"me", "us"}), "")


def is_thing(word):
    return word == "table" or bool(word) and unknown(word)


def other_thing(words, asked):
    """Does another task come with a thing of its own: "water the plant", "switch off the lights", "turn on the tv"?"""
    for i, w in enumerate(words):
        if not re.fullmatch(OTHER_ACTIONS, w) and (not unknown(w) or w in HARMLESS or w.endswith("ing") or tells_when(words, i) or
                                                  w in ("tell", "ask", "say", "remind", "let", "help")):
            continue
        start = next((k for k in range(i, 0, -1) if words[k - 1] not in HARMLESS and words[k - 1] not in CALLS), 0)
        if (asked is None or i < asked) and start and words[start - 1] not in ("and", "then"):
            continue                                                        # "i finished the puzzle, bring me ...": no task for the robot
        if asked is not None and i < asked and not {"and", "then"} & set(words[i + 1:asked]):
            continue
        j = i + 2 if words[i + 1:i + 2] and words[i + 1] in ("on", "off", "up", "down", "out") else i + 1
        if (w in ("turn", "switch") and words[i + 1:i + 2] == ["on"] and words[i + 2:i + 3] and words[i + 2].startswith("#") or
                words[j + 1:j + 2] and words[j] in DETERMINERS and unknown(words[j + 1])):
            return True
    return False


def read(text):
    """The (object, room) an instruction asks for, or Refused. The checks are the table of section 4.4, in its order: the first that applies decides."""
    t = normalise(text)
    numbered = re.compile(r"\bbedroom (?:(?:no|number) )?(?:\d+|one|" + NUMBERS.replace(" ", "|") + r")\b")
    rest = numbered.sub("bedroom", t)                                       # the number of a bedroom is not a number of blocks
    if re.search(rf"\b(?:{NOT})\b", rest):                                  # row 2
        raise Refused("INVALID_REQUEST", "Say what to fetch, without 'not', 'no' or 'except'.")
    if re.search(rf"\b(?:{MANY})\b", rest):                                 # row 3
        raise Refused("INVALID_REQUEST", "One block from one room per command.")
    spoken = rooms_named(t).split()
    said = set(spoken) & set(COLOURS)                                       # also "the blue sofa", which ``places`` writes as "#"
    words = places(spoken)
    s = " ".join(words)
    if re.search(rf"\b(?:{NUMBER})\b", s):
        raise Refused("INVALID_REQUEST", "One block from one room per command.")
    pause = clauses(text, words) if any(stranger(words, i) for i in range(len(words))) else ()
    colours, named, asked, strange, second = find_object(words, pause)
    if (strange or set(words) & OTHER_COLOURS or re.search(rf"\b(?:{OTHER_THINGS})\b", s) or other_thing(words, asked) or      # row 4
            any(w in ("and", "or", "plus", "with") and words[i + 1:i + 2] and words[i + 1] in ("the", "a", "an", "my", "some") and
                is_thing(words[i + 2:i + 3][0] if w == "with" and words[i + 2:] else noun_after(words, i)) for i, w in enumerate(words))):
        raise Refused("UNSUPPORTED_OBJECT", "Only the red, blue and green blocks can be fetched.")
    if second or several(s):                                                 # row 3 again: "the cube next to the red one", "... and the cube"
        raise Refused("INVALID_REQUEST", "One block from one room per command.")
    if len(said) > 1:                                                       # row 5
        raise Refused("INVALID_REQUEST", "Two different colours are named; one block per command.")
    if not named:                                                           # row 6
        raise Refused("UNSUPPORTED_OBJECT", "No supported object is named.")
    if said - colours:
        raise Refused("INVALID_REQUEST", "Which block: say the colour just before it, like 'the red block'.")
    goals, rooms, beside, from_hall = follow(words, asked)
    if "@OTHER@" in rooms or any(                                           # row 7, but not "in the kitchen near the bathroom"
            w == "@OTHER@" and (not rooms or words[i - 1] not in BESIDE | {"of"}) for i, w in enumerate(words)):
        raise Refused("INVALID_LOCATION", "That room is not one the robot can fetch from.")
    if from_hall:                                                           # row 8
        raise Refused("PLAN_NOT_POSSIBLE", "The robot fetches from other rooms, not from the hall.")
    who = receiver(words)
    if set(goals) - AT_HOME or who:                                         # row 9
        raise Refused("PLAN_NOT_POSSIBLE", "The robot can only bring a block to the drop table in the hall" + (f", not to '{who}'." if who else "."))
    for i, w in enumerate(words):                                           # row 4 again, now that nobody is meant: "find the scissors and the red block"
        thing = noun_after(words, i) if w in VERBS - GO | {"get"} else ""   # "I need a hammer", not "get ready", "I want Taylor to ..."
        if is_thing(thing) and not (w in ("get", "need", "want") and thing == words[i + 1]) and not re.fullmatch(
                f"{QUESTION}|{OTHER_ACTIONS}|{NO_THING}", thing):
            raise Refused("UNSUPPORTED_OBJECT", "Only the red, blue and green blocks can be fetched.")
    end = words[:-1] if words[-1] in FETCH else words                       # "kitchen red block bring"
    question = re.search("[?\u061f]", unicodedata.normalize("NFKD", text)) and not re.search(r"(?i)\b(?:from|please|pls|plz)\b", text)
    short = (all(w in SHORT_FORM or w.startswith("@") for w in end) and     # "the red block from the kitchen, please"
             not re.search(rf"\b(?:{'|'.join(WHERE | TOWARDS)}) {_BLOCK}\b", s) and not question)    # "any red block in the kitchen?"
    if (re.search(rf"\b(?:{OTHER_ACTIONS}|{TIMES})\b", s) or
            re.search(rf"\b(?:i|we) (?:want to )?(?:{'|'.join(GO)})(?: (?:{'|'.join(PREPOSITIONS | ADVERBS)}|#))* "    # "i go to the kitchen and get ..."
                      rf"(?:@(?!HALL)|(?:and|to) (?:{'|'.join(FETCH)})\b)", s) or
            asked is None and not short or                                  # "move it from the kitchen", not "move it from the window": where to?
            asked is not None and words[asked] in PUT | MOVE and "from @" not in s and not set(goals) & AT_HOME):
        raise Refused("INVALID_REQUEST", "The robot can only fetch a block. Say for example: bring the red block from the kitchen.")
    for i, w in enumerate(words):                                           # a word without a job is never skipped
        if (stranger(words, i) or w == "look" and words[i - 1] in ("and", "then")) and i > (asked or 0):
            thing = words[i - 1] in NOUNS | {"and", "or", "plus", "with"} and not acts(words, i + 1) and not re.fullmatch(NO_NOUN, w)
            raise Refused("UNSUPPORTED_OBJECT" if thing else "INVALID_REQUEST", f"The planner does not understand '{w}'. Say for example: "
                          "bring the red block from the kitchen.")
    if doubt := maybe_a_no(spoken, pauses(text)):
        raise Refused("INVALID_REQUEST", f"The planner does not understand '{doubt}'. Say for example: bring the red block from the kitchen.")
    if breaks_off(words):
        raise Refused("INVALID_REQUEST", "The sentence seems to be cut off. Say for example: bring the red block from the kitchen.")
    if beside and not rooms:
        raise Refused("INVALID_REQUEST", "Say which room the block is in, not what it is near.")
    if "@BEDROOM@" in rooms:                                                # row 11
        raise Refused("INVALID_REQUEST", "Which bedroom: 1 or 2?")
    if len(rooms) > 1:                                                      # row 12
        raise Refused("INVALID_REQUEST", "Two rooms are named; one room per command.")
    if not rooms or rooms[0].strip("@") not in ROOMS:                       # row 13
        raise Refused("INVALID_REQUEST", "No room is named.")
    return (colours.pop().upper() + "_BLOCK" if colours else "ANY_BLOCK"), rooms[0].strip("@")


def check_scene(obj, room, scene):
    if scene["robot_at"] != "HALL":
        raise Refused("PLAN_NOT_POSSIBLE", "The robot is not at home.")
    if scene["holding"] is not None:
        raise Refused("PLAN_NOT_POSSIBLE", "The robot is already holding something.")
    if scene["free_drop_slots"] < 1:
        raise Refused("PLAN_NOT_POSSIBLE", "The drop table is full. Press Reset.")
    if obj in scene["delivered"]:
        raise Refused("PLAN_NOT_POSSIBLE", "That block is already on the drop table.")
    if not next(r["reachable"] for r in scene["rooms"] if r["name"] == room):
        raise Refused("PLAN_NOT_POSSIBLE", "That room cannot be reached.")


def steps(obj, room):
    return [{"action": "GO_TO", "location": room}, {"action": "FIND", "object": obj}, {"action": "PICK", "object": obj},
            {"action": "GO_TO", "location": "HALL"}, {"action": "PLACE", "location": "DROP_TABLE"}, {"action": "END"}]


def plan(request):
    try:
        if not REQUEST.is_valid(request):
            raise Refused("INVALID_REQUEST", "The request does not follow the v3 request schema.")
        if not request["instruction"].strip():
            raise Refused("INVALID_REQUEST", "The instruction is empty.")
        obj, room = read(request["instruction"])
        check_scene(obj, room, request["scene"])
    except Refused as e:
        return 422, {"spec_version": VERSION, "error": {"code": e.code, "message": e.message}}
    return 200, {"spec_version": VERSION, "steps": steps(obj, room), "confidence": CONFIDENCE}
