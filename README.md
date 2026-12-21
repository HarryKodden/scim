# Repository Coverage

[Full report](https://htmlpreview.github.io/?https://github.com/HarryKodden/scim/blob/python-coverage-comment-action-data/htmlcov/index.html)

| Name                                 |    Stmts |     Miss |   Cover |   Missing |
|------------------------------------- | -------: | -------: | ------: | --------: |
| code/auth.py                         |       17 |        0 |    100% |           |
| code/bulk/\_\_init\_\_.py            |        0 |        0 |    100% |           |
| code/bulk/executor.py                |      110 |       11 |     90% |24, 26, 75, 132, 146, 169, 208, 221-222, 237-238 |
| code/data/groups.py                  |       66 |        9 |     86% |57, 83, 90-98, 117 |
| code/data/plugins/\_\_init\_\_.py    |       18 |        4 |     78% |21, 24, 27, 30 |
| code/data/plugins/file.py            |       31 |        0 |    100% |           |
| code/data/plugins/headscale.py       |      770 |      247 |     68% |28, 43, 45, 61-65, 105, 143, 149-150, 174, 179-189, 192, 228, 243-250, 264-266, 272-274, 291, 295, 297, 305-310, 315-321, 329-334, 349-356, 365, 368-369, 375-380, 382, 411-413, 415-419, 424, 447, 451, 453, 458, 469, 485-497, 509-510, 522-524, 536, 541, 544, 549, 570, 575, 594-613, 622, 625, 631, 639, 642-646, 649-684, 694, 701, 705, 707, 721-723, 741-742, 749, 756-759, 763, 769, 771-772, 776, 797-801, 808-811, 824, 840-854, 866-869, 871-877, 879, 884-887, 891, 896, 934-935, 969-973, 976-987, 995, 1007-1013, 1019-1033, 1040, 1044-1046, 1050, 1057, 1074 |
| code/data/users.py                   |       55 |        8 |     85% |49, 78, 85-93 |
| code/events/\_\_init\_\_.py          |       35 |        2 |     94% |    45, 94 |
| code/events/async\_jobs.py           |      202 |       38 |     81% |49, 54-58, 108, 118-122, 135-137, 165-167, 175, 181, 184, 187-188, 194, 225-234, 240-241, 273-274, 281-283, 307 |
| code/events/builder.py               |      107 |       15 |     86% |82-84, 87-89, 120-132, 192 |
| code/events/config.py                |       29 |        2 |     93% |    38, 42 |
| code/events/delivery/\_\_init\_\_.py |        2 |        0 |    100% |           |
| code/events/delivery/dispatch.py     |       27 |        4 |     85% |34-35, 45-46 |
| code/events/delivery/poll.py         |       59 |        1 |     98% |        31 |
| code/events/delivery/push.py         |       36 |        0 |    100% |           |
| code/events/feed\_events.py          |       79 |       13 |     84% |43, 49, 59-66, 79, 81, 95, 97, 109, 124, 139, 149 |
| code/events/feed\_registry.py        |       88 |       18 |     80% |41-54, 83, 90-91, 98-101, 126, 136 |
| code/events/keys.py                  |       79 |        5 |     94% |38, 63-64, 108, 135 |
| code/events/mapping.py               |       15 |        0 |    100% |           |
| code/events/prefer.py                |       17 |        2 |     88% |     28-29 |
| code/events/publisher.py             |       37 |        7 |     81% |60, 67-74, 111-117 |
| code/events/signing.py               |       16 |        0 |    100% |           |
| code/events/ssf/\_\_init\_\_.py      |        4 |        0 |    100% |           |
| code/events/ssf/auth.py              |       25 |        1 |     96% |        43 |
| code/events/ssf/constants.py         |       10 |        0 |    100% |           |
| code/events/ssf/delivery.py          |       55 |       10 |     82% |38, 40, 44, 48, 68-81, 83 |
| code/events/ssf/fanout.py            |       23 |       11 |     52% | 20, 23-32 |
| code/events/ssf/metadata.py          |       47 |        4 |     91% |35, 47, 70, 74 |
| code/events/ssf/store.py             |      121 |       16 |     87% |52-53, 91, 112-113, 120, 127, 131, 145, 159, 166-171 |
| code/events/ssf/streams.py           |       89 |       12 |     87% |24, 39, 42, 52, 54, 62, 89, 102, 108, 130, 148, 154 |
| code/events/ssf/tokens.py            |       22 |        2 |     91% |    19, 40 |
| code/filter.py                       |      197 |       32 |     84% |138-139, 162-165, 201, 217-243, 260-261, 268, 290, 299, 306 |
| code/main.py                         |       57 |       10 |     82% |87-91, 95-97, 119, 123 |
| code/routers/\_\_init\_\_.py         |      218 |       21 |     90% |39, 78, 117-118, 191, 250, 256, 261, 267-268, 297, 317, 337-338, 369, 373-375, 390-391, 394 |
| code/routers/async\_results.py       |       11 |        0 |    100% |           |
| code/routers/bulk.py                 |       29 |        3 |     90% | 35, 63-64 |
| code/routers/config.py               |       12 |        0 |    100% |           |
| code/routers/feeds.py                |       32 |        0 |    100% |           |
| code/routers/groups.py               |       81 |       11 |     86% |143-147, 155, 163-164, 184, 188, 213-216 |
| code/routers/resource.py             |       20 |        0 |    100% |           |
| code/routers/schema.py               |       18 |        0 |    100% |           |
| code/routers/ssf.py                  |      229 |       44 |     81% |53, 56, 103, 106, 118-119, 125, 128, 137-138, 147, 154, 159, 162, 169, 172, 186, 204, 213, 221, 240, 244, 248, 250, 253, 278, 283, 286, 290, 296, 300-302, 306, 315-324 |
| code/routers/users.py                |      124 |       22 |     82% |162-173, 189-195, 224, 230-234, 242, 251-252, 264-273, 294, 320-321 |
| code/schema.py                       |      159 |       10 |     94% |68-69, 98, 232, 247, 369-370, 398-401 |
| code/scim\_errors.py                 |       58 |        6 |     90% |42, 109, 119-125, 146 |
| code/services/\_\_init\_\_.py        |        0 |        0 |    100% |           |
| code/services/groups.py              |       83 |       16 |     81% |36-37, 53-54, 73-74, 79, 84, 92-93, 105, 108, 112-113, 137-138 |
| code/services/users.py               |      101 |       14 |     86% |41, 55-56, 75-76, 89, 97-98, 117-118, 139, 145-146, 156 |
| code/versioning.py                   |       73 |       14 |     81% |21-24, 30, 36, 43-45, 53, 60, 89, 92, 105 |
| test/conftest.py                     |       66 |       21 |     68% |31-51, 67-68, 73-74, 79-80, 85-86, 91-92 |
| test/test\_async\_jobs\_unit.py      |       24 |        0 |    100% |           |
| test/test\_async\_requests.py        |      150 |        5 |     97% |   258-265 |
| test/test\_auth.py                   |        8 |        0 |    100% |           |
| test/test\_bulk.py                   |      104 |        3 |     97% |14-15, 196 |
| test/test\_config.py                 |       18 |        0 |    100% |           |
| test/test\_docs.py                   |        3 |        0 |    100% |           |
| test/test\_events.py                 |       72 |        0 |    100% |           |
| test/test\_events\_config.py         |       43 |        0 |    100% |           |
| test/test\_feeds.py                  |      106 |        0 |    100% |           |
| test/test\_filter.py                 |      242 |        0 |    100% |           |
| test/test\_group.py                  |      104 |        0 |    100% |           |
| test/test\_headscale.py              |      226 |       26 |     88% |16, 18, 26, 30-31, 52, 60, 64, 66, 80, 97, 104, 113, 122, 125, 136-139, 146, 153-157, 168, 173 |
| test/test\_health.py                 |        6 |        0 |    100% |           |
| test/test\_phase3.py                 |       81 |        0 |    100% |           |
| test/test\_poll\_unit.py             |       52 |        0 |    100% |           |
| test/test\_push.py                   |       58 |        0 |    100% |           |
| test/test\_resource.py               |       22 |        0 |    100% |           |
| test/test\_routers\_utils.py         |       57 |        0 |    100% |           |
| test/test\_schema.py                 |       80 |        0 |    100% |           |
| test/test\_scim\_errors.py           |       77 |        0 |    100% |           |
| test/test\_services.py               |      113 |        0 |    100% |           |
| test/test\_ssf\_discovery.py         |       47 |        0 |    100% |           |
| test/test\_ssf\_transmitter.py       |      200 |        1 |     99% |       385 |
| test/test\_user.py                   |       71 |        0 |    100% |           |
| test/test\_validation.py             |       10 |        0 |    100% |           |
| **TOTAL**                            | **5833** |  **701** | **88%** |           |


## Setup coverage badge

Below are examples of the badges you can use in your main branch `README` file.

### Direct image

[![Coverage badge](https://raw.githubusercontent.com/HarryKodden/scim/python-coverage-comment-action-data/badge.svg)](https://htmlpreview.github.io/?https://github.com/HarryKodden/scim/blob/python-coverage-comment-action-data/htmlcov/index.html)

This is the one to use if your repository is private or if you don't want to customize anything.

### [Shields.io](https://shields.io) Json Endpoint

[![Coverage badge](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/HarryKodden/scim/python-coverage-comment-action-data/endpoint.json)](https://htmlpreview.github.io/?https://github.com/HarryKodden/scim/blob/python-coverage-comment-action-data/htmlcov/index.html)

Using this one will allow you to [customize](https://shields.io/endpoint) the look of your badge.
It won't work with private repositories. It won't be refreshed more than once per five minutes.

### [Shields.io](https://shields.io) Dynamic Badge

[![Coverage badge](https://img.shields.io/badge/dynamic/json?color=brightgreen&label=coverage&query=%24.message&url=https%3A%2F%2Fraw.githubusercontent.com%2FHarryKodden%2Fscim%2Fpython-coverage-comment-action-data%2Fendpoint.json)](https://htmlpreview.github.io/?https://github.com/HarryKodden/scim/blob/python-coverage-comment-action-data/htmlcov/index.html)

This one will always be the same color. It won't work for private repos. I'm not even sure why we included it.

## What is that?

This branch is part of the
[python-coverage-comment-action](https://github.com/marketplace/actions/python-coverage-comment)
GitHub Action. All the files in this branch are automatically generated and may be
overwritten at any moment.