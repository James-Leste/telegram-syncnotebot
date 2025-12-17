# Thought Bot (@syncnotebot)
## Commands
### Setup command
1. `/start` Explain tools
2. `/token <token>` Setup Github Access Token
3. `/url <url>` Setup Github repository Access Token
4. `/dir <absolute path>` Configure the path to put note
	- Update the /dir command so that it takes /token and /url as prerequisites, if any of them are missing, give an info notifying which is missing (or both)
	- It need to check whether the `/dir` exists in git repo.
		- If the dir does not exist, then `/dir` is added unsuccessfully
	- Also needs and solution to input dir names that contain `<Space>`, such as "0 Inbox"
	- The dir will see the top level as work dir, so the path will only need `<first-level dir>/<second-leve>/..` and so on
5. `/status` Prints a list of the all attributes and their values
### Note Taking Command
1. `/note <optional title>` Start a note taking process
	- If `title` is not provided, prompt for a title input
	- If `title` is provided, prompt a list input
	- During title/content input, any other commands are note valid
## Exceptions
Unknown commands are responded with the same thing as `/start`
## Workflow
1. New user: use `/start` to start the journey. Set `token`, `url` and `dir` one by one
2. If any of the info is not set, `/note` should not work and print the same as `/start`
3. After note title and content, the new note should be stored as `<url>/title.md` with the content and be pushed to the remote

