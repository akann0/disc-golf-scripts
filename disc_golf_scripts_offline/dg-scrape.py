import time, csv
from matplotlib.pylab import rint
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options

from google.oauth2 import service_account
from googleapiclient.discovery import build

SPREADSHEET_ID = "1FJ-2RdfF3Hxt81f5PAuHfc5yQ6NXpoGffKKvDkEJ-jQ"
SLEEP_TIME = 8
CSV_FILE = "pdga_stats.csv"


FPOINT_TYPES = [
    "fpoints_score",
    "fpoints_posBonus",
    "fpoints_leadCards",
    "fpoints_parked",
    "fpoints_placement",
    "fpoints_eagles",
]

"""
To Fix:
 - fix ties for all positional bonuses (ROADBLOCKED: waiting for league response on how to)
 - figure out how to score DNF's (ROADBLOCKED: waiting for Aidan response) 
 - make it work and test it live
"""

POSITIONAL_TYPES = ["Driver", "Accuracy", "Putter"]
LEAD_CARD_MULTIPLIER = 0.5 

POSITIONS = ["Driver", "Putter", "Accuracy", "Flex1", "Flex2", "Bench1", "Bench2"]


def get_driver(url):
    # Optional: run headless (no browser UI)
    options = Options()
    options.add_argument("--headless")

    # Path to chromedriver, or just use "chromedriver" if it's in PATH
    service = Service()

    # Launch browser
    driver = webdriver.Chrome(service=service, options=options)

    # Open a website
    driver.get(url)

    return driver

def get_columns(driver):
    # find the table element
    table = driver.find_element(By.CLASS_NAME, "stats-full-table")

    # get all tracked stats, in order
    tracked_stats = list()
    header_row = table.find_element(By.CLASS_NAME, "header-row")
    header_cells = header_row.find_elements(By.CLASS_NAME, "header-col")
    for cell in header_cells:
        # sanity check me - i need to know what this is
        label = cell.find_element(By.CLASS_NAME, "label-2-bold")
        if label.text == "":
            # give me everything about this cell
            tracked_stats.append(label.get_attribute("textContent"))
        else:
            tracked_stats.append(label.text)
    return tracked_stats, table

def get_data_from_table(driver, tracked_stats, table):
    data = list()

    # find all rows in the table
    rows = table.find_elements(By.CLASS_NAME, "table-row")
    # iterate through the rows and print the text
    for row in rows:  # limit to first 25 rows for testing
        player_data = dict()

        cols = row.find_elements(By.CLASS_NAME, "cell-wrapper")
        for i, col in enumerate(cols):
            if i < len(tracked_stats):
                value_elements = col.find_elements(By.TAG_NAME, "span") if col.find_elements(By.TAG_NAME, "span") else list()
                value = "N/A"  # default value if nothing is found
                if len(value_elements) > 0:
                    if len(value_elements) == 2:
                        if len(value_elements[1].text.split("/")) == 2:
                            player_data[tracked_stats[i] + "_made"] = value_elements[1].text.split("/")[0]  # raw score
                            player_data[tracked_stats[i] + "_attempted"] = value_elements[1].text.split("/")[1]  # total attempts
                    value = value_elements[0].text
                if tracked_stats[i] == "Player":
                    # Skip the player name column
                    first_name = col.find_element(By.CLASS_NAME, "player-first-name").text
                    last_name = col.find_element(By.CLASS_NAME, "player-last-name").text
                    value = f"{first_name} {last_name}"  
                elif tracked_stats[i] == "Total":
                    # print everything so i can see what must be done
                    value = col.find_element(By.CLASS_NAME, "round-score").text if col.find_elements(By.CLASS_NAME, "round-score") else "N/A"
                elif tracked_stats[i] == "Spread":
                    # If an eagle occured, we need to get the bonus point
                    eags = col.find_elements(By.CLASS_NAME, "spread-left-2")
                    if len(eags) > 0:
                        player_data["Eagles"] = (int(eags[0].get_attribute("title").replace("%", "")) + 1) // 2
                    else:
                        player_data["Eagles"] = 0
                player_data[tracked_stats[i]] = value
        data.append(player_data)
    return data

def get_teams(sheet_name, spreadsheet_id):
    creds = service_account.Credentials.from_service_account_file(
        "key.json",
        scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"]  # or .spreadsheets for write too
    )


    # Build Sheets API service
    service = build("sheets", "v4", credentials=creds)

    # Range to read
    range_name = f"{sheet_name}!B6:AS12"

    # Make the API call
    result = service.spreadsheets().values().get(
        spreadsheetId=spreadsheet_id,
        range=range_name
    ).execute()
    values = result.get("values", [])

    teams = list()
    for i in range(0, 37, 9):
        team = dict()
        for j in range(7):
            team[POSITIONS[j]] = values[j][i]
        teams.append(team)

    # So the players in each position are grouped together, for scoring
    positions_dict = dict()
    for i in range(3):
        position = list()
        for j in range(5):
            position.append(teams[j][POSITIONS[i]])
        positions_dict[POSITIONS[i]] = position

    return teams, positions_dict

def save_data_file(data, filename, tracked_stats=None):
    with open("pdga_stats.csv", "w", newline="", encoding="utf-8") as csvfile:
        fieldnames = data[0].keys() if data else tracked_stats
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)

        writer.writeheader()
        for row in data:
            writer.writerow(row)

def get_placement_points(rank):
    if rank == "1":
        return 10
    elif rank in ["2", "T2"]:
        return 5
    elif rank in ["3", "T3"]:
        return 3
    return 0

def get_accuracy(player):
    return float(player['Fairway'].replace("%", "")) if player['Fairway'] != "N/A" else 0.0

def get_approach(player):
    return float(player['C1Reg'].replace("%", "")) if player['C1Reg'] != "N/A" else 0.0

def get_c2reg(player):
    return float(player['C2Reg'].replace("%", "")) if player['C2Reg'] != "N/A" else 0.0

def get_putt(player):
    if 'C1XPutting_attempted' not in player or 'C2Putting_attempted' not in player:
        return 0
    return float((int(player['C1XPutting_made']) + int(player['C2Putting_made'])) / (int(player['C1XPutting_attempted']) + int(player['C2Putting_attempted']))) * 100 if (player['C1XPutting_attempted'] != "" and player['C2Putting_attempted'] != "") else 0.0

def get_leaderboard_index(player, index):
    if index == "Driver":
        return get_accuracy(player)
    elif index == "Accuracy":
        # Use C1Reg as primary metric, C2Reg as tiebreaker
        # Multiply C1Reg by 1000 and add C2Reg to create a composite score
        # This ensures C1Reg is the primary factor while C2Reg breaks ties
        return get_approach(player) * 1000 + get_c2reg(player) * 0.001
    elif index == "Putter":
        return get_putt(player)

def add_sort_delete(leaderboard, value, index):
    # add the value to the leaderboard
    leaderboard.append({'value': value, 'index': index})
    # sort the leaderboard by value in descending order
    leaderboard.sort(key=lambda x: x['value'], reverse=True)
    # if there are more than 3 players, remove the last one
    if len(leaderboard) > 2:
        leaderboard.pop()
    return leaderboard

def calculate_fpoints(data, positions_dict, lead_cards=list()):
    #TODO: Eagle points
    leaderboard_indexes = {
        "Driver": list(),
        "Accuracy": list(),
        "Putter": list()
    }

    # first iteration - scoring and parked points added, while positional values are stored
    for player, index in zip(data, range(len(data))):
        player['fpoints_score'] = 0-int(player['Total']) if player['Total'] not in ["DNF", "E"] else 0
        player['fpoints_parked'] = int(player['Parked_made']) if player['Parked'] != "N/A" else 0
        player['fpoints_eagles'] = player['Eagles'] if 'Eagles' in player else 0
        player['fpoints_placement'] = get_placement_points(player['#'])

        for pos in POSITIONAL_TYPES:
            if positions_dict == None or player['Player'] in positions_dict[pos]: #TODO: this in .py file
                if (len(leaderboard_indexes[pos]) < 2 or get_leaderboard_index(player, pos) > leaderboard_indexes[pos][-1]['value']):
                    leaderboard_indexes[pos] = add_sort_delete(leaderboard_indexes[pos], get_leaderboard_index(player, pos), index)

        # Lead Card Points
        # TODO: adjust code to work for majors (four rounds)
        player['fpoints_leadCards'] = 0.0  # default value
        for lead_card in lead_cards:
            if player['Player'] in lead_card:
                player['fpoints_leadCards'] += (0-LEAD_CARD_MULTIPLIER) * float(lead_card[player['Player']])
            
        

    # second iteration - calculate positional bonus points
    for i in range(len(data)):
        player = data[i]

        for pos in POSITIONAL_TYPES:
            for j in range(2):
                if len(leaderboard_indexes[pos]) < j+1:
                    print("Not enough players in leaderboard for position:", pos, leaderboard_indexes[pos])
                    continue
                elif leaderboard_indexes[pos][j]['index'] == i:
                    print(f"Player {player['Player']} has {leaderboard_indexes[pos][j]['value']} in {pos} at index {j}")
                    player[f'fpoints_posBonus'] = 7 if j == 0 else 4
                    break
        player['fpoints_posBonus'] = 0 if 'fpoints_posBonus' not in player else player['fpoints_posBonus']

        fpoints = 0.0
        for pos in FPOINT_TYPES:
            fpoints += float(player[pos]) if pos in player else 0.0
            # print(f"fpoints @ {pos} for {player['Player']}: {float(player[pos]) if pos in player else 0.0}")
        player['fpoints'] = float(fpoints)
    return data

def get_url_round_x(old_url, x):
    old_url = old_url.split("/")  # remove query params
    old_url[-1] = f"cards?round={str(x)}"  # change the last part to round=2
    return "/".join(old_url)  # rejoin the parts into a URL

def get_name(player_name_element):
    first_name = player_name_element.find_element(By.CLASS_NAME, "player-first-name").text
    last_name = player_name_element.find_element(By.CLASS_NAME, "player-last-name").text
    return f"{first_name} {last_name}"

def get_lead_card_bonus(url, round_number, driver):
    print(f"Getting lead card bonuses for round {round_number}...")
    driver.get(get_url_round_x(url, round_number))
    time.sleep(SLEEP_TIME)  # Wait for the page to load
    not_playoffs = driver.find_element(By.ID, "pool-null") #skip playoff rounds, if applicable
    tableau = not_playoffs.find_element(By.CLASS_NAME, "scores-full-table")
    rows = tableau.find_elements(By.CLASS_NAME, "table-row")
    lead_card_data = dict()

    for row in rows[:4]:
        player_name = get_name(row.find_element(By.CLASS_NAME, "player-full-name"))
        round_scores = row.find_elements(By.CLASS_NAME, "round-score")
        lead_card_data[player_name] = round_scores[1].text
                
    print("Lead card data:", lead_card_data)
    return lead_card_data

def get_all_lead_card_bonuses(url, driver):
    '''
    Gets the lead card bonuses for all rounds of a tournament.
    Returns a dictionary with player names as keys and their lead card bonuses as values.
    '''
    lead_card_bonuses = list()
    for i in range(2, 6):  # Assuming there are 5 rounds
        lcb = get_lead_card_bonus(url, i, driver)
        if lcb not in lead_card_bonuses:
            lead_card_bonuses.append(lcb)
        else:
            break
    return lead_card_bonuses

def set_first_row():
    fieldnames = {
        "values": [
            {"userEnteredValue": {"stringValue": "Player"}},
        ]
    }
    for field in FPOINT_TYPES:
        fieldnames["values"].append({"userEnteredValue": {"stringValue": field}})
    fieldnames["values"].append({"userEnteredValue": {"stringValue": "fpoints"}})
    return fieldnames

def gen_row(player):
    row = {
        "values": [
            {"userEnteredValue": {"stringValue": player["Player"]}},
        ]
    }
    for field in FPOINT_TYPES:
        if field in player.keys():
            row["values"].append({"userEnteredValue": {"numberValue": player[field]}})
        else:
            row["values"].append({"userEnteredValue": {"numberValue": 0}})
    row["values"].append({"userEnteredValue": {"numberValue": player["fpoints"] if "fpoints" in player else 0}})
    return row

def make_data_excel_friendly(data):
    pdga_data = list()
    pdga_data.append(set_first_row())
    for player in data:
        row = gen_row(player)
        pdga_data.append(row)
    return pdga_data

def get_scores(data, player_name):
    '''
    Returns the score for a player, or 0 if the player is not found.
    '''
    for player in data:
        if player['Player'] == player_name:
            return player
    return {
        "score": 0,
        "fpoints": 0,
    }

def match_aidan_scoring_spreadsheet(data, teams):
    '''
    Places to improve:
    - This function iterates through data linearly, while reformatting data into a dictionary would shorten runtime
    - This function will just change the 'score' field; if you want to show the calculation in the spreadsheet, it must be updated to include placing bonuses
    '''
    pdga_data = list()
    for i in range(len(POSITIONS)):
        pdga_data.append({
            "values": []
        })

    for team in teams:
        for j, position in enumerate(POSITIONS):
            player = get_scores(data, team[position])
            pdga_data[j]["values"].append({"userEnteredValue": {"stringValue": team[position]}})
            pdga_data[j]["values"].append({"userEnteredValue": {"numberValue": player.get("fpoints", 0)}})  # Placeholder for fpoints
            for point_type in FPOINT_TYPES:
                value = player.get(point_type, 0)
                pdga_data[j]["values"].append({"userEnteredValue": {"numberValue": value}})  # Placeholder for placing bonus
            pdga_data[j]["values"].append({"userEnteredValue": {"stringValue": ""}})  # Placeholder for fpoints placement
    return pdga_data


    credentials = service_account.Credentials.from_service_account_file("key.json", scopes=["https://www.googleapis.com/auth/spreadsheets"])
    service = build("sheets", "v4", credentials=credentials)

    request = service.spreadsheets().get(spreadsheetId=SPREADSHEET_ID, ranges=[], includeGridData=False)
    sheet_props = request.execute()

    print("data:", data[:3])
    pdga_data = make_data_excel_friendly(data)

    request_body = {
        "requests": [
            {
                "updateCells": {
                    "rows": pdga_data,
                    "fields": "*",
                    "start": {
                        "sheetId": 0,
                        "rowIndex": 0,
                        "columnIndex": 0
                    }
                }
            }
        ]
    }

    # Execute the batchUpdate
    response = service.spreadsheets().batchUpdate(
        spreadsheetId=SPREADSHEET_ID,
        body=request_body
    ).execute()

def set_unrostered_player_data(data, teams):
    '''
    Creates Excel-friendly data for players not on any team.
    Returns a list with player names and their total fantasy points.
    '''
    # Get all rostered players
    rostered_players = set()
    for team in teams:
        for position in POSITIONS:
            if team[position]:  # Check if position is not empty
                rostered_players.add(team[position])
    
    # Find unrostered players
    unrostered_data = []
    
    # Add header row
    header_row = {
        "values": [
            {"userEnteredValue": {"stringValue": "Player"}},
            {"userEnteredValue": {"stringValue": "Total Fantasy Points"}}
        ]
    }
    unrostered_data.append(header_row)
    
    # Add unrostered players with their fantasy points
    for player in data:
        player_name = player.get('Player', '')
        if player_name and player_name not in rostered_players:
            player_row = {
                "values": [
                    {"userEnteredValue": {"stringValue": player_name}},
                    {"userEnteredValue": {"numberValue": player.get('fpoints', 0)}}
                ]
            }
            unrostered_data.append(player_row)
    
    return unrostered_data

def new_update_spreadsheet(teams, data, sheet_id, spreadsheet_id):
    credentials = service_account.Credentials.from_service_account_file("key.json", scopes=["https://www.googleapis.com/auth/spreadsheets"])
    service = build("sheets", "v4", credentials=credentials)

    request = service.spreadsheets().get(spreadsheetId=spreadsheet_id, ranges=[], includeGridData=False)
    sheet_props = request.execute()

    pdga_data = match_aidan_scoring_spreadsheet(data, teams)
    unrostered_player_data = set_unrostered_player_data(data, teams)

    request_body = {
        "requests": [
            {
                "updateCells": {
                    "rows": pdga_data,
                    "fields": "*",
                    "start": {
                        "sheetId": sheet_id,
                        "rowIndex": 5,
                        "columnIndex": 1
                    }
                }
            },
            {
                "updateCells": {
                    "rows": unrostered_player_data,
                    "fields": "*",
                    "start": {
                        "sheetId": sheet_id,
                        "rowIndex": 17,
                        "columnIndex": 1
                    }
                }
            }
        ]
    }

    # Execute the update
    response = service.spreadsheets().batchUpdate(
        spreadsheetId=COPY_SPREADSHEET_ID,
        body=request_body
    ).execute()

def get_data_scrape(url, spreadsheet_id, sheet_id, sheet_name):
    driver = get_driver(url)
    teams, positions = get_teams(sheet_name, spreadsheet_id)
    time.sleep(SLEEP_TIME)  # wait for the page to load
    columns, table = get_columns(driver)
    data = get_data_from_table(driver, columns, table)
    lead_cards = get_all_lead_card_bonuses(url, driver)
    data = calculate_fpoints(data, positions, lead_cards)
    driver.quit()
    # save_data_file(data, CSV_FILE, columns)
    new_update_spreadsheet(teams, data, sheet_id, spreadsheet_id)

R4_URL = "https://www.pdga.com/live/event/90652/MPO/stats?round=All"
R5_URL = "https://www.pdga.com/live/event/89546/MPO/stats?round=All"
SHEET_NAME = "Week5x"  # Name of the sheet to read from
COPY_SPREADSHEET_ID = "1P5C87QLKHutBbr2qITHTIhT5ieCKU9tsBT7ad2C5sbU"
SHEET_ID = 1288372335  # Sheet ID for the "Week 5" sheet in the copy spreadsheet
get_data_scrape(R5_URL, COPY_SPREADSHEET_ID, SHEET_ID, SHEET_NAME)
