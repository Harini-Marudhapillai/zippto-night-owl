# Put the app on the web (Streamlit Community Cloud)

data.zip is in this folder so the hosted app can build its database. **Use a PRIVATE GitHub repository.**

1. github.com > New repository > Private > Create.
2. "uploading an existing file" > drag in everything from the extracted folder, including data.zip
   and the .streamlit folder > Commit.
3. share.streamlit.io > sign in with GitHub and allow access to private repositories.
4. Create app > pick the repository, branch main, main file app.py.
5. Advanced settings > Python 3.12 > Deploy.
6. In the app's Share settings, choose who can view it (make it public for judges if the rules allow;
   visitors can then download filtered order data).

The first start takes longer while packages install and the database builds.
