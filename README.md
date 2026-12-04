<!-- Update profile/config.json and run python profile/render.py --readme. -->

<p align="center">
  <img src="profile/cards/header.svg" width="100%" alt="Developer profile" />
</p>

<p align="center">
  <img src="https://komarev.com/ghpvc/?username=Lekshan-Rajapaksha&amp;color=FF8A3D&amp;style=flat-square&amp;label=PROFILE+VIEWS" alt="Profile views" />
</p>

<p align="center">
  <img src="profile/cards/about.svg" width="100%" alt="About me" />
</p>

<p align="center">
  <img src="profile/cards/tech-stack.svg" width="100%" alt="Tech Stack" />
</p>

<p align="center">
  <img src="profile/cards/github-stats.svg" width="49%" alt="GitHub Stats" />
  <img src="profile/cards/languages.svg" width="49%" alt="Most Used Languages" />
</p>

<p align="center">
  <img src="profile/cards/streak.svg" width="100%" alt="Contribution Streak" />
</p>

<p align="center">
  <img src="profile/cards/contribution-tetris.svg" width="100%" alt="Contribution Tetris" />
</p>

<p align="center">
  <img src="profile/cards/contribution-activity.svg" width="100%" alt="Contribution Activity" />
</p>

<p align="center">
  <img src="profile/cards/trophies.svg" width="100%" alt="Trophy Cabinet" />
</p>

<p align="center">
  <img src="profile/cards/achievements.svg" width="100%" alt="GitHub Achievements" />
</p>

## Pinned Projects

<p align="center">
  <a href="https://github.com/Lekshan-Rajapaksha/Adept-test-app"><img src="profile/cards/project-1.svg" width="49%" alt="adept" /></a>
  <a href="https://github.com/Lekshan-Rajapaksha/Money--Flow-Pro"><img src="profile/cards/project-2.svg" width="49%" alt="money flow" /></a>
</p>

<p align="center">
  <a href="https://github.com/Lekshan-Rajapaksha/drew"><img src="profile/cards/project-3.svg" width="49%" alt="drew" /></a>
  <a href="https://github.com/Lekshan-Rajapaksha/ai_new"><img src="profile/cards/project-4.svg" width="49%" alt="university ai" /></a>
</p>

<p align="center">
  <a href="mailto:hello@example.com"><img src="profile/cards/link-gmail.svg" width="13.4%" alt="Email" /></a>
  <a href="https://www.linkedin.com/"><img src="profile/cards/link-linkedin.svg" width="13.4%" alt="LinkedIn" /></a>
  <a href="https://github.com/Lekshan-Rajapaksha"><img src="profile/cards/link-github.svg" width="13.4%" alt="GitHub" /></a>
</p>

<p align="center">
  <img src="profile/cards/footer.svg" width="100%" alt="Thanks for stopping by" />
</p>

<details>

<summary>Profile card setup</summary>

Edit `profile/config.json` with your own information and set `sample` to `false`. Replace each project and coding platform URL with your own link. Run the following commands from the repository root.

```sh
python -m pip install fonttools pillow
python profile/render.py --readme
```

Set `GITHUB_TOKEN` in your local environment for live GitHub statistics. For scheduled updates, add a `PROFILE_TOKEN` Actions secret if the built-in workflow token cannot read the GitHub GraphQL user fields. When GitHub statistics, achievements, or the avatar are unavailable, the affected cards label the example data.

Use `STATIC=1 python profile/render.py` for still SVGs. GitHub users with reduced motion enabled see the finished composition. The public profile views badge tracks visits once you publish the README with your username.

</details>
